"""Transactional local audit history. Times are Unix milliseconds.

Only the trusted controller supplies paths and audit facts. A record never
authorizes execution. Propagate HistoryError and stop on required write failure.
"""
import ctypes as c
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
import uuid
from contextlib import contextmanager
from typing import get_args

from codeguard.schemas.actions import ResolvedAction
from codeguard.schemas.results import ExecutionResult, PolicyDecision
from .models import AuditEvent, HistoryEntry, Session, Usage, RULE, SID


class HistoryError(RuntimeError):
    """Storage unavailable, invalid audit data or conflicting lifecycle."""


def _require(condition):
    if not condition:
        raise HistoryError("Invalid or conflicting history state")


def _key(value):
    _require(type(value) is str and 0 < len(value) <= 4096)
    return hashlib.sha256(value.encode()).hexdigest()


def _now():
    return time.time_ns() // 1_000_000


def _windows_private(path, create=False):
    """Create an inheritable, user-only DACL or verify a single user ACE."""
    api = c.WinDLL("advapi32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)
    ptr, word = c.c_void_p, c.c_ulong
    token, size = ptr(), word()
    _require(api.OpenProcessToken(ptr(-1), 8, c.byref(token)))
    try:
        api.GetTokenInformation(token, 1, None, 0, c.byref(size))
        buf = c.create_string_buffer(size.value)
        _require(api.GetTokenInformation(token, 1, buf, size, c.byref(size)))
        user = ptr.from_buffer(buf)
    finally:
        kernel.CloseHandle(token)

    descriptor = ptr()
    name = c.c_wchar_p(str(path))
    try:
        if create:
            class Attributes(c.Structure):
                _fields_ = [("length", word), ("descriptor", ptr), ("inherit", c.c_int)]

            sid = c.c_wchar_p()
            _require(api.ConvertSidToStringSidW(user, c.byref(sid)))
            try:
                acl = f"D:P(A;OICI;FA;;;{sid.value})"
            finally:
                kernel.LocalFree(sid)
            _require(api.ConvertStringSecurityDescriptorToSecurityDescriptorW(
                c.c_wchar_p(acl), 1, c.byref(descriptor), None))
            attrs = Attributes(c.sizeof(Attributes), descriptor, 0)
            _require(kernel.CreateDirectoryW(name, c.byref(attrs)))
            return

        dacl, owner = ptr(), ptr()
        _require(api.GetNamedSecurityInfoW(name, 1, 5, c.byref(owner), None,
                                          c.byref(dacl), None, c.byref(descriptor)) == 0)
        _require(owner.value and (api.EqualSid(user, owner) or api.IsWellKnownSid(owner, 26)))
        _require(dacl.value and c.c_ushort.from_address(dacl.value + 4).value == 1)
        ace = ptr()
        _require(api.GetAce(dacl, 0, c.byref(ace)))
        # ACCESS_ALLOWED_ACE: header, access mask, then trustee SID.
        _require(c.c_ubyte.from_address(ace.value).value == 0)
        _require(api.EqualSid(user, ptr(ace.value + 8)))
        if path.is_dir():
            _require(c.c_ubyte.from_address(ace.value + 1).value & 3 == 3)
    finally:
        if descriptor.value:
            kernel.LocalFree(descriptor)


def _inspect(path, directory=False):
    info = path.lstat()
    _require((stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode))
    _require(not getattr(info, "st_file_attributes", 0) & 0x400)
    _require(directory or info.st_nlink == 1)
    if os.name == "nt":
        _windows_private(path)
    else:
        _require(info.st_uid == os.getuid() and info.st_mode & 0o077 == 0)


def _private_folder(folder, project, initialize):
    _require(folder.is_absolute() and ".." not in folder.parts)
    if os.name == "nt":
        _require(len(folder.drive) == 2 and ":" not in str(folder)[2:])
    for parent in reversed(folder.parents):
        if parent.exists():
            info = parent.lstat()
            _require(stat.S_ISDIR(info.st_mode) and
                     not getattr(info, "st_file_attributes", 0) & 0x400)
        _require(not (parent / ".git").exists())
    _require(not folder.resolve().is_relative_to(project))
    _require(not (folder / ".git").exists())
    if initialize and not folder.exists():
        folder.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name == "nt":
            _windows_private(folder, True)
        else:
            folder.mkdir(mode=0o700)
    _inspect(folder, True)


def read_private_runtime(folder, project):
    """Read bounded operator settings using the same private ACL as history."""
    _private_folder(folder, project, False)
    path = folder / "runtime.json"
    _inspect(path)
    with path.open("rb") as stream:
        data = stream.read(65537)
    _require(len(data) <= 65536)
    return data.decode("utf-8")


def prepare_private_db(folder, project, name, initialize):
    """Validate the private folder and return a user-only database path.

    Shared by every local database so the ACL, reparse-point and link checks
    have exactly one implementation. `name` is a trusted constant file name.
    """
    _require(type(name) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,30}\.db", name))
    _private_folder(folder, project, initialize)
    db = folder / name
    for suffix in ("-journal", "-wal", "-shm"):
        side = db.with_name(db.name + suffix)
        if os.path.lexists(side):
            _inspect(side)
    if initialize and not os.path.lexists(db):
        os.close(os.open(db, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    _inspect(db)
    return db


def _prepare(folder, project, initialize):
    return prepare_private_db(folder, project, "history.db", initialize)


_SCHEMA = (
    """CREATE TABLE sessions(
        session_id TEXT PRIMARY KEY NOT NULL, project_key TEXT NOT NULL,
        status TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL)""",
    "CREATE UNIQUE INDEX active ON sessions(project_key) WHERE status='CREATED'",
    "CREATE INDEX recent ON sessions(project_key,created_at DESC,session_id DESC)",
    """CREATE TABLE actions(
        session_id TEXT REFERENCES sessions ON DELETE CASCADE, action_key TEXT,
        operation TEXT NOT NULL, digest TEXT NOT NULL,
        PRIMARY KEY(session_id,action_key)) WITHOUT ROWID""",
    """CREATE TABLE policy_decisions(
        session_id TEXT, action_key TEXT, decision TEXT NOT NULL,
        rule_id TEXT NOT NULL, policy_hash TEXT NOT NULL, approval_key TEXT,
        PRIMARY KEY(session_id,action_key),
        FOREIGN KEY(session_id,action_key) REFERENCES actions ON DELETE CASCADE) WITHOUT ROWID""",
    """CREATE TABLE executions(
        session_id TEXT, action_key TEXT, status TEXT NOT NULL, exit_code INTEGER,
        duration_ms INTEGER NOT NULL CHECK(duration_ms>=0), timed_out INTEGER NOT NULL,
        PRIMARY KEY(session_id,action_key),
        FOREIGN KEY(session_id,action_key) REFERENCES policy_decisions ON DELETE CASCADE) WITHOUT ROWID""",
    """CREATE TABLE events(
        session_id TEXT REFERENCES sessions ON DELETE CASCADE, sequence INTEGER,
        timestamp INTEGER NOT NULL, kind TEXT NOT NULL, action_key TEXT,
        input_tokens INTEGER, output_tokens INTEGER, cost_usd_micros INTEGER,
        PRIMARY KEY(session_id,sequence),
        FOREIGN KEY(session_id,action_key) REFERENCES actions ON DELETE CASCADE) WITHOUT ROWID""",
)
_APP = 0x43474831


def _page(limit, offset):
    _require(type(limit) is int and 1 <= limit <= 200)
    _require(type(offset) is int and 0 <= offset <= 1_000_000)


def _validated(model, value):
    _require(type(value) is model)
    return model.model_validate(dict(value))


class HistoryStore:
    """One project per instance. directory is a trusted private test/OS location."""

    def __init__(self, project_root, *, directory=None, retention_days=30):
        self.project = Path(project_root).resolve(strict=True)
        _require(self.project.is_dir())
        self.project_key = _key(os.path.normcase(str(self.project)))
        if directory is None:
            home = Path(os.environ.get("LOCALAPPDATA", "")) if os.name == "nt" else Path.home() / ".local/share"
            directory = home / "CodeGuardAI"
        self.directory = Path(directory)
        _require(type(retention_days) is int and 1 <= retention_days <= 3650)
        self.retention_days = retention_days

    @contextmanager
    def _transaction(self, *, initialize=False, read=False):
        conn = None
        try:
            path = _prepare(self.directory, self.project, initialize)
            conn = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True,
                                   isolation_level=None, timeout=2)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA secure_delete=ON")
            conn.execute("PRAGMA synchronous=FULL")
            # Bound database growth to 128 MiB. A full database fails explicitly.
            page_size = conn.execute("PRAGMA page_size").fetchone()[0]
            pages = (128 * 1024 * 1024) // page_size
            _require(conn.execute(f"PRAGMA max_page_count={pages}").fetchone()[0] <= pages)
            _require(conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete")
            conn.execute("BEGIN" if read else "BEGIN IMMEDIATE")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            app = conn.execute("PRAGMA application_id").fetchone()[0]
            if initialize and version == app == 0:
                _require(not conn.execute("SELECT 1 FROM sqlite_master").fetchone())
                for sql in _SCHEMA:
                    conn.execute(sql)
                conn.execute(f"PRAGMA application_id={_APP}")
                conn.execute("PRAGMA user_version=1")
            else:
                _require(version == 1 and app == _APP)
            actual = {r[0] for r in conn.execute(
                "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL")}
            _require(actual == set(_SCHEMA))
            yield conn
            conn.commit()
        except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError, RuntimeError) as exc:
            if conn is not None and conn.in_transaction:
                conn.rollback()
            if isinstance(exc, HistoryError):
                raise
            raise HistoryError("History operation failed") from None
        finally:
            if conn is not None:
                conn.close()

    def migrate(self, *, prune=True):
        with self._transaction(initialize=True) as db:
            _require(db.execute("PRAGMA quick_check").fetchone()[0] == "ok")
            _require(not db.execute("PRAGMA foreign_key_check").fetchone())
            if prune:
                self._prune(db)

    def _session(self, db, sid, active=True):
        _require(type(sid) is str and re.fullmatch(SID, sid))
        row = db.execute("SELECT * FROM sessions WHERE session_id=? AND project_key=?",
                         (sid, self.project_key)).fetchone()
        _require(row and (not active or row["status"] == "CREATED"))
        return Session(**dict(row))

    @staticmethod
    def _event(db, sid, kind, key=None, usage=None):
        stamp = _now()
        db.execute("""INSERT INTO events SELECT ?,coalesce(max(sequence),0)+1,?,?,?,?,?,?
                      FROM events WHERE session_id=?""",
                   (sid, stamp, kind, key, usage.input_tokens if usage else None,
                    usage.output_tokens if usage else None,
                    usage.cost_usd_micros if usage else None, sid))
        db.execute("UPDATE sessions SET updated_at=? WHERE session_id=?", (stamp, sid))

    def start_session(self) -> str:
        sid = uuid.uuid4().hex
        with self._transaction() as db:
            self._prune(db)
            now = _now()
            db.execute("INSERT INTO sessions VALUES(?,?,'CREATED',?,?)",
                       (sid, self.project_key, now, now))
            self._event(db, sid, "START")
        return sid

    def append_event(self, event: AuditEvent) -> None:
        with self._transaction() as db:
            event = _validated(AuditEvent, event)
            self._session(db, event.session_id)
            _require((event.kind == "USAGE") == (event.usage is not None))
            usage = _validated(Usage, event.usage) if event.usage is not None else None
            self._event(db, event.session_id, event.kind, usage=usage)

    def record_policy(self, sid, action: ResolvedAction, decision: PolicyDecision,
                      *, approval_reference=None):
        with self._transaction() as db:
            self._session(db, sid)
            action = _validated(ResolvedAction, action)
            decision = _validated(PolicyDecision, decision)
            _require(re.fullmatch(RULE, decision.rule_id))
            key = _key(action.action_id)
            db.execute("INSERT INTO actions VALUES(?,?,?,?)",
                       (sid, key, action.operation, action.action_digest))
            db.execute("INSERT INTO policy_decisions VALUES(?,?,?,?,?,?)",
                       (sid, key, decision.decision, decision.rule_id, decision.policy_hash,
                        None if approval_reference is None else _key(approval_reference)))
            self._event(db, sid, "POLICY", key)

    def record_result(self, sid, result: ExecutionResult):
        with self._transaction() as db:
            self._session(db, sid)
            result = _validated(ExecutionResult, result)
            key = _key(result.action_id)
            row = db.execute("""SELECT decision FROM policy_decisions
                              WHERE session_id=? AND action_key=?""", (sid, key)).fetchone()
            _require(row and row[0] == "ALLOW")
            db.execute("INSERT INTO executions VALUES(?,?,?,?,?,?)",
                       (sid, key, result.status, result.exit_code,
                        result.duration_ms, int(result.timed_out)))
            self._event(db, sid, "RESULT", key)

    def finish_session(self, sid, status):
        with self._transaction() as db:
            self._session(db, sid)
            _require(status in get_args(Session.model_fields["status"].annotation)
                     and status != "CREATED")
            if status == "COMPLETED":
                _require(not db.execute("""SELECT 1 FROM policy_decisions p
                    LEFT JOIN executions x USING(session_id,action_key)
                    WHERE p.session_id=? AND (p.decision!='ALLOW' OR x.status IS NOT 'SUCCESS')
                    LIMIT 1""", (sid,)).fetchone())
            db.execute("UPDATE sessions SET status=? WHERE session_id=?", (status, sid))
            self._event(db, sid, "END")

    def recover_interrupted(self, sid):
        """Call only after the controller confirms this session's writer has stopped."""
        self.finish_session(sid, "INTERRUPTED")

    def get_session(self, sid) -> Session:
        """Read a single validated session scoped to this project."""
        with self._transaction(read=True) as db:
            return self._session(db, sid, active=False)

    def list_sessions(self, *, status=None, limit=50, offset=0) -> list[Session]:
        _page(limit, offset)
        _require(status is None or status in get_args(Session.model_fields["status"].annotation))
        with self._transaction(read=True) as db:
            return [Session(**dict(r)) for r in db.execute("""
                SELECT * FROM sessions WHERE project_key=? AND (? IS NULL OR status=?)
                ORDER BY created_at DESC,session_id DESC LIMIT ? OFFSET ?""",
                (self.project_key, status, status, limit, offset))]

    def list_events(self, sid, *, kind=None, limit=50, offset=0) -> list[HistoryEntry]:
        _page(limit, offset)
        _require(kind is None or kind in get_args(HistoryEntry.model_fields["kind"].annotation))
        with self._transaction(read=True) as db:
            self._session(db, sid, False)
            rows = db.execute("""SELECT e.*,a.operation,a.digest,p.decision,p.rule_id,
                p.policy_hash,p.approval_key,x.status,x.exit_code,x.duration_ms,x.timed_out
                FROM events e LEFT JOIN actions a USING(session_id,action_key)
                LEFT JOIN policy_decisions p USING(session_id,action_key)
                LEFT JOIN executions x ON x.session_id=e.session_id AND x.action_key=e.action_key
                  AND e.kind='RESULT'
                WHERE e.session_id=? AND (? IS NULL OR e.kind=?)
                ORDER BY e.sequence LIMIT ? OFFSET ?""", (sid, kind, kind, limit, offset))
            entries = []
            for row in rows:
                data = dict(row)
                usage = {k: data.pop(k) for k in Usage.model_fields}
                if data["kind"] == "USAGE":
                    data["usage"] = Usage(**usage)
                if data["timed_out"] is not None:
                    _require(data["timed_out"] in (0, 1))
                    data["timed_out"] = bool(data["timed_out"])
                entries.append(HistoryEntry(**data))
            return entries

    def delete_session(self, sid):
        with self._transaction() as db:
            _require(self._session(db, sid, False).status != "CREATED")
            db.execute("DELETE FROM sessions WHERE session_id=?", (sid,))

    def _prune(self, db):
        return db.execute("""DELETE FROM sessions WHERE project_key=?
            AND status!='CREATED' AND updated_at<?""",
            (self.project_key, _now() - self.retention_days * 86_400_000)).rowcount

    def prune(self) -> int:
        with self._transaction() as db:
            return self._prune(db)
