"""Durable agent memory. One SQLite database per user, keyed by project.

Design constraints taken from the V2 report:

* SQLite is the source of truth. Large source artifacts are not stored here;
  chunks are referenced by content hash and described by a redacted term bag.
* Knowledge is keyed by repository identity, branch and pinned commit. A new
  commit does not silently reuse an old file's index: callers ask for a commit
  and get only that commit's rows.
* A model suggestion never becomes a trusted fact. `verified` is set only from
  bound runtime evidence, through `record_experience(verified=True)`, and the
  schema refuses a verified row without an evidence kind.
* The user can inspect and delete everything.

This is a separate database from history.db on purpose: the audit store
validates its schema byte for byte and must stay exactly what it is.
"""
import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from codeguard.memory import redaction
from codeguard.memory.vectors import DIMENSIONS, embed, pack, unpack
from codeguard.storage.history import prepare_private_db

_APP = 0x43474D32  # "CGM2"
_VERSION = 1
_MAX_BYTES = 256 * 1024 * 1024

KEY = r"[0-9a-f]{32}"
SHA = r"[0-9a-f]{64}"
COMMIT = r"[0-9a-f]{40}"

OUTCOMES = ("verified", "reported", "failed", "blocked", "no_patch",
            "declined")
DECISIONS = ("approval", "rejection", "preference", "convention")
EVIDENCE = ("runtime_tests", "static_only", "none")


class MemoryError_(RuntimeError):
    """Memory unavailable, invalid input or conflicting state."""


def _require(condition, message="Invalid or conflicting memory state"):
    if not condition:
        raise MemoryError_(message)


def _now():
    return time.time_ns() // 1_000_000


def _text(value, limit, *, allow_empty=False):
    _require(type(value) is str and len(value) <= limit, "Oversized or non-text field")
    _require(allow_empty or value.strip() != "", "Empty field")
    return value


def _json(value, limit=8000):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    _require(len(raw) <= limit, "Oversized structured field")
    return raw


_SCHEMA = (
    """CREATE TABLE projects(
        project_id TEXT PRIMARY KEY NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('local','github')),
        label TEXT NOT NULL,
        created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL) WITHOUT ROWID""",
    """CREATE TABLE repo_sessions(
        session_key TEXT PRIMARY KEY NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
        branch TEXT NOT NULL, commit_sha TEXT NOT NULL,
        scope TEXT NOT NULL CHECK(scope IN ('archive','source-only','local')),
        snapshot_sha256 TEXT NOT NULL,
        file_count INTEGER NOT NULL CHECK(file_count>=0),
        byte_count INTEGER NOT NULL CHECK(byte_count>=0),
        runtime TEXT NOT NULL,
        created_at INTEGER NOT NULL, last_seen_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL) WITHOUT ROWID""",
    "CREATE INDEX session_project ON repo_sessions(project_id,last_seen_at DESC)",
    """CREATE TABLE task_runs(
        run_id TEXT PRIMARY KEY NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
        session_key TEXT, task TEXT NOT NULL, mode TEXT NOT NULL,
        request TEXT NOT NULL, issue_number INTEGER,
        state TEXT NOT NULL, stop_code TEXT, stop_reason TEXT, remediation TEXT,
        commit_sha TEXT NOT NULL, audit_session TEXT,
        started_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
        finished_at INTEGER) WITHOUT ROWID""",
    "CREATE INDEX run_project ON task_runs(project_id,started_at DESC,run_id DESC)",
    """CREATE TABLE checkpoints(
        run_id TEXT NOT NULL REFERENCES task_runs ON DELETE CASCADE,
        sequence INTEGER NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL,
        payload TEXT NOT NULL, created_at INTEGER NOT NULL,
        PRIMARY KEY(run_id,sequence)) WITHOUT ROWID""",
    """CREATE TABLE decisions(
        decision_id TEXT PRIMARY KEY NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
        run_id TEXT, kind TEXT NOT NULL, subject TEXT NOT NULL, detail TEXT NOT NULL,
        approved INTEGER NOT NULL CHECK(approved IN (0,1)),
        created_at INTEGER NOT NULL) WITHOUT ROWID""",
    "CREATE INDEX decision_project ON decisions(project_id,created_at DESC)",
    """CREATE TABLE experiences(
        experience_id TEXT PRIMARY KEY NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
        run_id TEXT, task TEXT NOT NULL, summary TEXT NOT NULL, lesson TEXT NOT NULL,
        outcome TEXT NOT NULL, evidence_kind TEXT NOT NULL,
        verified INTEGER NOT NULL CHECK(verified IN (0,1)),
        commit_sha TEXT NOT NULL, paths TEXT NOT NULL, terms TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        CHECK(verified=0 OR (outcome='verified' AND evidence_kind='runtime_tests')))
        WITHOUT ROWID""",
    "CREATE INDEX experience_project ON experiences(project_id,created_at DESC)",
    """CREATE TABLE code_files(
        project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
        commit_sha TEXT NOT NULL, path TEXT NOT NULL,
        content_sha256 TEXT NOT NULL, language TEXT NOT NULL,
        lines INTEGER NOT NULL CHECK(lines>=0), bytes INTEGER NOT NULL CHECK(bytes>=0),
        is_test INTEGER NOT NULL CHECK(is_test IN (0,1)),
        indexed_at INTEGER NOT NULL,
        PRIMARY KEY(project_id,commit_sha,path)) WITHOUT ROWID""",
    """CREATE TABLE code_symbols(
        project_id TEXT NOT NULL, commit_sha TEXT NOT NULL, path TEXT NOT NULL,
        symbol TEXT NOT NULL, qualified TEXT NOT NULL, kind TEXT NOT NULL,
        start_line INTEGER NOT NULL CHECK(start_line>0),
        end_line INTEGER NOT NULL CHECK(end_line>0),
        FOREIGN KEY(project_id,commit_sha,path) REFERENCES code_files ON DELETE CASCADE)""",
    "CREATE INDEX symbol_lookup ON code_symbols(project_id,commit_sha,symbol)",
    "CREATE INDEX symbol_path ON code_symbols(project_id,commit_sha,path)",
    """CREATE TABLE code_chunks(
        chunk_id TEXT PRIMARY KEY NOT NULL,
        project_id TEXT NOT NULL, commit_sha TEXT NOT NULL, path TEXT NOT NULL,
        symbol TEXT NOT NULL, kind TEXT NOT NULL,
        start_line INTEGER NOT NULL CHECK(start_line>0),
        end_line INTEGER NOT NULL CHECK(end_line>0),
        content_sha256 TEXT NOT NULL, terms TEXT NOT NULL, vector BLOB NOT NULL,
        FOREIGN KEY(project_id,commit_sha,path) REFERENCES code_files ON DELETE CASCADE)
        WITHOUT ROWID""",
    "CREATE INDEX chunk_scope ON code_chunks(project_id,commit_sha)",
    """CREATE TABLE settings(
        project_id TEXT PRIMARY KEY NOT NULL REFERENCES projects ON DELETE CASCADE,
        retention_days INTEGER NOT NULL CHECK(retention_days BETWEEN 1 AND 3650),
        remember_code INTEGER NOT NULL CHECK(remember_code IN (0,1)),
        remember_experiences INTEGER NOT NULL CHECK(remember_experiences IN (0,1)),
        updated_at INTEGER NOT NULL) WITHOUT ROWID""",
)


def project_id(kind, identity):
    """Stable opaque id. The identity string itself is never stored."""
    import hashlib
    _require(kind in ("local", "github"), "Unknown project kind")
    _require(type(identity) is str and identity.strip(), "Empty project identity")
    return hashlib.sha256(("%s\x00%s" % (kind, identity)).encode("utf-8")).hexdigest()[:32]


class MemoryStore:
    """Durable memory for one user profile. Every call is project scoped."""

    def __init__(self, project_root, *, directory=None, retention_days=90):
        self.project = Path(project_root).resolve(strict=True)
        _require(self.project.is_dir(), "Project root must be a directory")
        if directory is None:
            home = (Path(os.environ.get("LOCALAPPDATA", "")) if os.name == "nt"
                    else Path.home() / ".local/share")
            directory = home / "CodeGuardAI"
        self.directory = Path(directory)
        _require(type(retention_days) is int and 1 <= retention_days <= 3650,
                 "Unsupported retention window")
        self.retention_days = retention_days

    # ---------------------------------------------------------------- plumbing

    @contextmanager
    def _transaction(self, *, initialize=False, read=False):
        conn = None
        try:
            path = prepare_private_db(self.directory, self.project, "memory.db", initialize)
            conn = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True,
                                   isolation_level=None, timeout=5)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA secure_delete=ON")
            conn.execute("PRAGMA synchronous=FULL")
            page = conn.execute("PRAGMA page_size").fetchone()[0]
            conn.execute("PRAGMA max_page_count=%d" % (_MAX_BYTES // page))
            conn.execute("BEGIN" if read else "BEGIN IMMEDIATE")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            app = conn.execute("PRAGMA application_id").fetchone()[0]
            if initialize and version == app == 0:
                _require(not conn.execute("SELECT 1 FROM sqlite_master").fetchone(),
                         "Unexpected existing memory schema")
                for sql in _SCHEMA:
                    conn.execute(sql)
                conn.execute("PRAGMA application_id=%d" % _APP)
                conn.execute("PRAGMA user_version=%d" % _VERSION)
            else:
                _require(version == _VERSION and app == _APP, "Unsupported memory database")
            actual = {r[0] for r in conn.execute(
                "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL")}
            _require(actual == set(_SCHEMA), "Memory schema does not match this build")
            yield conn
            conn.commit()
        except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError,
                RuntimeError) as exc:
            if conn is not None and conn.in_transaction:
                conn.rollback()
            if isinstance(exc, MemoryError_):
                raise
            raise MemoryError_("Memory operation failed") from None
        finally:
            if conn is not None:
                conn.close()

    def migrate(self, *, prune=True):
        with self._transaction(initialize=True) as db:
            _require(db.execute("PRAGMA quick_check").fetchone()[0] == "ok",
                     "Memory database failed its integrity check")
            _require(not db.execute("PRAGMA foreign_key_check").fetchone(),
                     "Memory database has dangling references")
            if prune:
                self._prune(db)
        return self

    # ---------------------------------------------------------------- projects

    def ensure_project(self, pid, kind, label):
        _require(re.fullmatch(KEY, pid or ""), "Invalid project id")
        _require(kind in ("local", "github"), "Unknown project kind")
        label = redaction.safe_label(label, 120) or kind
        now = _now()
        with self._transaction() as db:
            db.execute("""INSERT INTO projects VALUES(?,?,?,?,?)
                ON CONFLICT(project_id) DO UPDATE SET label=excluded.label,updated_at=?""",
                (pid, kind, label, now, now, now))
            db.execute("""INSERT INTO settings VALUES(?,?,1,1,?)
                ON CONFLICT(project_id) DO NOTHING""", (pid, self.retention_days, now))
        return pid

    def projects(self, limit=50):
        with self._transaction(read=True) as db:
            return [dict(r) for r in db.execute(
                "SELECT * FROM projects ORDER BY updated_at DESC LIMIT ?", (int(limit),))]

    def settings(self, pid):
        with self._transaction(read=True) as db:
            row = db.execute("SELECT * FROM settings WHERE project_id=?", (pid,)).fetchone()
        return dict(row) if row else dict(project_id=pid, retention_days=self.retention_days,
                                          remember_code=1, remember_experiences=1,
                                          updated_at=0)

    def update_settings(self, pid, *, retention_days=None, remember_code=None,
                        remember_experiences=None):
        current = self.settings(pid)
        days = current["retention_days"] if retention_days is None else int(retention_days)
        _require(1 <= days <= 3650, "Unsupported retention window")
        code = current["remember_code"] if remember_code is None else int(bool(remember_code))
        exp = (current["remember_experiences"] if remember_experiences is None
               else int(bool(remember_experiences)))
        with self._transaction() as db:
            _require(db.execute("SELECT 1 FROM projects WHERE project_id=?", (pid,)).fetchone(),
                     "Unknown project")
            db.execute("""INSERT INTO settings VALUES(?,?,?,?,?)
                ON CONFLICT(project_id) DO UPDATE SET retention_days=excluded.retention_days,
                remember_code=excluded.remember_code,
                remember_experiences=excluded.remember_experiences,
                updated_at=excluded.updated_at""", (pid, days, code, exp, _now()))
        return self.settings(pid)

    # -------------------------------------------------------- repo sessions

    def save_session(self, *, session_key, pid, branch, commit_sha, scope,
                     snapshot_sha256, file_count, byte_count, runtime, ttl_seconds=86400):
        _require(re.fullmatch(r"[A-Za-z0-9_-]{16,64}", session_key or ""), "Invalid session key")
        _require(re.fullmatch(COMMIT, commit_sha or "") or scope == "local",
                 "A pinned commit is required for an imported session")
        _require(re.fullmatch(SHA, snapshot_sha256 or ""), "Invalid snapshot digest")
        _require(scope in ("archive", "source-only", "local"), "Unknown session scope")
        now = _now()
        with self._transaction() as db:
            _require(db.execute("SELECT 1 FROM projects WHERE project_id=?", (pid,)).fetchone(),
                     "Unknown project")
            db.execute("""INSERT INTO repo_sessions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(session_key) DO UPDATE SET last_seen_at=excluded.last_seen_at,
                expires_at=excluded.expires_at,runtime=excluded.runtime""",
                (session_key, pid, _text(branch, 120, allow_empty=True),
                 commit_sha or "", scope, snapshot_sha256, int(file_count), int(byte_count),
                 _text(runtime, 200, allow_empty=True), now, now,
                 now + int(ttl_seconds) * 1000))
        return session_key

    def touch_session(self, session_key, *, ttl_seconds=86400):
        now = _now()
        with self._transaction() as db:
            changed = db.execute(
                "UPDATE repo_sessions SET last_seen_at=?,expires_at=? WHERE session_key=?",
                (now, now + int(ttl_seconds) * 1000, session_key)).rowcount
        return bool(changed)

    def get_session(self, session_key):
        with self._transaction(read=True) as db:
            row = db.execute("SELECT * FROM repo_sessions WHERE session_key=?",
                             (session_key,)).fetchone()
        return dict(row) if row else None

    def sessions(self, pid=None, *, include_expired=False, limit=25):
        now = _now()
        with self._transaction(read=True) as db:
            rows = db.execute("""SELECT s.*,p.label,p.kind FROM repo_sessions s
                JOIN projects p USING(project_id)
                WHERE (? IS NULL OR s.project_id=?) AND (?=1 OR s.expires_at>?)
                ORDER BY s.last_seen_at DESC LIMIT ?""",
                (pid, pid, int(include_expired), now, int(limit)))
            return [dict(r) for r in rows]

    def forget_session(self, session_key):
        with self._transaction() as db:
            return bool(db.execute("DELETE FROM repo_sessions WHERE session_key=?",
                                   (session_key,)).rowcount)

    # ------------------------------------------------------------- task runs

    def start_run(self, *, pid, session_key, task, mode, request, issue_number,
                  commit_sha, state, audit_session=None):
        run_id = uuid.uuid4().hex
        now = _now()
        with self._transaction() as db:
            _require(db.execute("SELECT 1 FROM projects WHERE project_id=?", (pid,)).fetchone(),
                     "Unknown project")
            db.execute("INSERT INTO task_runs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (run_id, pid, session_key, _text(task, 40),
                        _text(mode, 20), redaction.safe_label(request, 600),
                        None if issue_number is None else int(issue_number),
                        _text(state, 40), None, None, None, commit_sha or "",
                        audit_session, now, now, None))
        return run_id

    def checkpoint(self, run_id, state, detail, payload=None):
        """Persist enough to resume or explain a run after a restart."""
        now = _now()
        body = _json(payload if payload is not None else {})
        with self._transaction() as db:
            _require(db.execute("SELECT 1 FROM task_runs WHERE run_id=?", (run_id,)).fetchone(),
                     "Unknown run")
            db.execute("""INSERT INTO checkpoints
                SELECT ?,coalesce(max(sequence),0)+1,?,?,?,? FROM checkpoints WHERE run_id=?""",
                (run_id, _text(state, 40), redaction.safe_label(detail, 300), body, now, run_id))
            db.execute("UPDATE task_runs SET state=?,updated_at=? WHERE run_id=?",
                       (state, now, run_id))

    def finish_run(self, run_id, state, *, stop_code=None, stop_reason=None,
                   remediation=None, audit_session=None):
        now = _now()
        with self._transaction() as db:
            _require(db.execute("SELECT 1 FROM task_runs WHERE run_id=?", (run_id,)).fetchone(),
                     "Unknown run")
            db.execute("""UPDATE task_runs SET state=?,stop_code=?,stop_reason=?,
                remediation=?,updated_at=?,finished_at=?,
                audit_session=coalesce(?,audit_session) WHERE run_id=?""",
                (_text(state, 40), stop_code,
                 redaction.safe_label(stop_reason or "", 400) or None,
                 redaction.safe_label(remediation or "", 400) or None,
                 now, now, audit_session, run_id))

    def get_run(self, run_id):
        with self._transaction(read=True) as db:
            row = db.execute("SELECT * FROM task_runs WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                return None
            run = dict(row)
            run["checkpoints"] = [dict(r) for r in db.execute(
                "SELECT * FROM checkpoints WHERE run_id=? ORDER BY sequence", (run_id,))]
            return run

    def runs(self, pid=None, *, limit=25, state=None):
        with self._transaction(read=True) as db:
            return [dict(r) for r in db.execute("""SELECT * FROM task_runs
                WHERE (? IS NULL OR project_id=?) AND (? IS NULL OR state=?)
                ORDER BY started_at DESC,run_id DESC LIMIT ?""",
                (pid, pid, state, state, int(limit)))]

    def resumable(self, pid, *, limit=5):
        """Runs that stopped mid-flight and still have a checkpoint to resume from."""
        with self._transaction(read=True) as db:
            return [dict(r) for r in db.execute("""SELECT r.*,
                (SELECT state FROM checkpoints c WHERE c.run_id=r.run_id
                 ORDER BY sequence DESC LIMIT 1) AS last_state
                FROM task_runs r WHERE r.project_id=? AND r.finished_at IS NULL
                ORDER BY r.updated_at DESC LIMIT ?""", (pid, int(limit)))]

    # ------------------------------------------------- decisions & experience

    def record_decision(self, *, pid, run_id, kind, subject, detail, approved):
        _require(kind in DECISIONS, "Unknown decision kind")
        decision_id = uuid.uuid4().hex
        with self._transaction() as db:
            db.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?)",
                       (decision_id, pid, run_id, kind,
                        redaction.safe_label(subject, 200),
                        redaction.safe_label(detail, 600, ), int(bool(approved)), _now()))
        return decision_id

    def decisions(self, pid, *, limit=50):
        with self._transaction(read=True) as db:
            return [dict(r) for r in db.execute("""SELECT * FROM decisions
                WHERE project_id=? ORDER BY created_at DESC LIMIT ?""", (pid, int(limit)))]

    def record_experience(self, *, pid, run_id, task, summary, lesson, outcome,
                          evidence_kind, verified, commit_sha, paths):
        """Store what a run actually established.

        `verified` is refused unless the outcome is a verified repair backed by
        runtime tests. The schema enforces the same rule, so a future caller
        cannot promote a guess by passing a flag.
        """
        _require(outcome in OUTCOMES, "Unknown outcome")
        _require(evidence_kind in EVIDENCE, "Unknown evidence kind")
        verified = int(bool(verified))
        _require(not verified or (outcome == "verified" and evidence_kind == "runtime_tests"),
                 "Only bound runtime evidence may be recorded as verified")
        if not self.settings(pid)["remember_experiences"]:
            return None
        experience_id = uuid.uuid4().hex
        touched = [p for p in (paths or []) if type(p) is str][:40]
        bag = redaction.query_terms(" ".join([summary or "", lesson or ""] + touched))
        with self._transaction() as db:
            db.execute("INSERT INTO experiences VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (experience_id, pid, run_id, _text(task, 40),
                        redaction.safe_label(summary, 600),
                        redaction.safe_label(lesson, 600, ) or "No reusable lesson recorded.",
                        outcome, evidence_kind, verified, commit_sha or "",
                        _json(touched), _json(list(bag[:60])), _now()))
        return experience_id

    def experiences(self, pid, *, limit=50, verified_only=False):
        with self._transaction(read=True) as db:
            return [dict(r) for r in db.execute("""SELECT * FROM experiences
                WHERE project_id=? AND (?=0 OR verified=1)
                ORDER BY verified DESC,created_at DESC LIMIT ?""",
                (pid, int(verified_only), int(limit)))]

    def recall(self, pid, query, *, limit=5):
        """Episodic recall for planning. Verified outcomes outrank guesses."""
        wanted = set(redaction.query_terms(query or ""))
        if not wanted:
            return []
        scored = []
        for row in self.experiences(pid, limit=200):
            try:
                bag = set(json.loads(row["terms"]))
            except (ValueError, TypeError):
                bag = set()
            overlap = len(wanted & bag)
            if not overlap:
                continue
            scored.append((row["verified"], overlap, row["created_at"], row))
        scored.sort(key=lambda item: (-item[0], -item[1], -item[2]))
        return [row for _, _, _, row in scored[:limit]]

    # ----------------------------------------------------------- code index

    def index_commit(self, *, pid, commit_sha, files, replace=True):
        """Store a commit's file, symbol and chunk index.

        `files` is an iterable of dicts from the intelligence indexer. Nothing
        here reads the filesystem: the caller supplies already verified bytes
        and this layer keeps only hashes, line ranges and redacted terms.
        """
        if not self.settings(pid)["remember_code"]:
            return dict(files=0, symbols=0, chunks=0, stored=False)
        now = _now()
        counts = dict(files=0, symbols=0, chunks=0, stored=True)
        with self._transaction() as db:
            _require(db.execute("SELECT 1 FROM projects WHERE project_id=?", (pid,)).fetchone(),
                     "Unknown project")
            if replace:
                db.execute("DELETE FROM code_files WHERE project_id=? AND commit_sha=?",
                           (pid, commit_sha))
            for entry in files:
                path = _text(entry["path"], 400)
                db.execute("INSERT OR REPLACE INTO code_files VALUES(?,?,?,?,?,?,?,?,?)",
                           (pid, commit_sha, path, entry["content_sha256"],
                            _text(entry.get("language") or "unknown", 40),
                            int(entry.get("lines", 0)), int(entry.get("bytes", 0)),
                            int(bool(entry.get("is_test"))), now))
                counts["files"] += 1
                for sym in entry.get("symbols", ()):
                    db.execute("INSERT INTO code_symbols VALUES(?,?,?,?,?,?,?,?)",
                               (pid, commit_sha, path, _text(sym["symbol"], 200),
                                _text(sym.get("qualified") or sym["symbol"], 300),
                                _text(sym.get("kind") or "symbol", 40),
                                int(sym["start_line"]), int(sym["end_line"])))
                    counts["symbols"] += 1
                for chunk in entry.get("chunks", ()):
                    bag = tuple(chunk.get("terms") or ())
                    vector = chunk.get("vector") or embed(bag)
                    db.execute("INSERT OR REPLACE INTO code_chunks VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                               (chunk["chunk_id"], pid, commit_sha, path,
                                _text(chunk.get("symbol") or "", 200, allow_empty=True),
                                _text(chunk.get("kind") or "block", 40),
                                int(chunk["start_line"]), int(chunk["end_line"]),
                                chunk["content_sha256"], _json(list(bag[:160]), 12000),
                                sqlite3.Binary(pack(vector))))
                    counts["chunks"] += 1
        return counts

    def indexed_commits(self, pid):
        with self._transaction(read=True) as db:
            return [dict(r) for r in db.execute("""SELECT commit_sha,count(*) AS files,
                max(indexed_at) AS indexed_at FROM code_files WHERE project_id=?
                GROUP BY commit_sha ORDER BY indexed_at DESC""", (pid,))]

    def stale_paths(self, pid, commit_sha, current):
        """Which indexed paths no longer match the current source.

        `current` maps path to content hash. Anything indexed for this commit
        whose hash differs, or which has vanished, must be reindexed before it
        is used as edit context. This is the freshness guard the report asks
        for: stale source must never be presented as the current commit.
        """
        with self._transaction(read=True) as db:
            rows = db.execute("""SELECT path,content_sha256 FROM code_files
                WHERE project_id=? AND commit_sha=?""", (pid, commit_sha)).fetchall()
        indexed = {r["path"]: r["content_sha256"] for r in rows}
        changed = [p for p, h in indexed.items() if current.get(p) != h]
        missing = [p for p in current if p not in indexed]
        return dict(changed=sorted(changed), missing=sorted(missing),
                    indexed=len(indexed), current=len(current))

    def invalidate_paths(self, pid, commit_sha, paths):
        with self._transaction() as db:
            removed = 0
            for path in paths:
                removed += db.execute("""DELETE FROM code_files
                    WHERE project_id=? AND commit_sha=? AND path=?""",
                    (pid, commit_sha, path)).rowcount
        return removed

    def find_symbol(self, pid, commit_sha, symbol, *, limit=12):
        """Exact symbol lookup. Definitions first, then everything else."""
        with self._transaction(read=True) as db:
            return [dict(r) for r in db.execute("""SELECT s.*,f.is_test,f.language
                FROM code_symbols s JOIN code_files f USING(project_id,commit_sha,path)
                WHERE s.project_id=? AND s.commit_sha=? AND s.symbol=? COLLATE NOCASE
                ORDER BY (s.kind IN ('function','method','class')) DESC,
                         f.is_test ASC, s.path, s.start_line LIMIT ?""",
                (pid, commit_sha, symbol, int(limit)))]

    def references(self, pid, commit_sha, symbol, *, tests_only=False, limit=20):
        """Chunks whose redacted term bag mentions a symbol — e.g. its tests."""
        needle = json.dumps(symbol.lower())
        with self._transaction(read=True) as db:
            return [dict(r) for r in db.execute("""SELECT c.*,f.is_test,f.language
                FROM code_chunks c JOIN code_files f USING(project_id,commit_sha,path)
                WHERE c.project_id=? AND c.commit_sha=? AND (?=0 OR f.is_test=1)
                  AND (c.symbol=? COLLATE NOCASE OR instr(c.terms,?)>0)
                ORDER BY f.is_test DESC,c.path,c.start_line LIMIT ?""",
                (pid, commit_sha, int(tests_only), symbol, needle, int(limit)))]

    def chunks(self, pid, commit_sha, *, limit=4000):
        with self._transaction(read=True) as db:
            return [dict(r) for r in db.execute("""SELECT c.*,f.is_test,f.language
                FROM code_chunks c JOIN code_files f USING(project_id,commit_sha,path)
                WHERE c.project_id=? AND c.commit_sha=? LIMIT ?""",
                (pid, commit_sha, int(limit)))]

    def chunk_vectors(self, pid, commit_sha):
        """(chunk_id, vector) pairs for building a search index."""
        with self._transaction(read=True) as db:
            rows = db.execute("""SELECT chunk_id,vector FROM code_chunks
                WHERE project_id=? AND commit_sha=?""", (pid, commit_sha)).fetchall()
        return [(r["chunk_id"], unpack(r["vector"])) for r in rows]

    # -------------------------------------------------------- user control

    def inspect(self, pid):
        """Everything memory holds about one project, for the Agent Memory tab."""
        with self._transaction(read=True) as db:
            def one(sql, args=()):
                return db.execute(sql, args).fetchone()[0]
            commits = [dict(r) for r in db.execute("""SELECT commit_sha,count(*) AS files
                FROM code_files WHERE project_id=? GROUP BY commit_sha""", (pid,))]
            row = db.execute("SELECT * FROM projects WHERE project_id=?", (pid,)).fetchone()
            counts = dict(
                repository_sessions=one("SELECT count(*) FROM repo_sessions WHERE project_id=?", (pid,)),
                task_runs=one("SELECT count(*) FROM task_runs WHERE project_id=?", (pid,)),
                checkpoints=one("""SELECT count(*) FROM checkpoints
                    WHERE run_id IN (SELECT run_id FROM task_runs WHERE project_id=?)""", (pid,)),
                decisions=one("SELECT count(*) FROM decisions WHERE project_id=?", (pid,)),
                experiences=one("SELECT count(*) FROM experiences WHERE project_id=?", (pid,)),
                verified_experiences=one("""SELECT count(*) FROM experiences
                    WHERE project_id=? AND verified=1""", (pid,)),
                indexed_files=one("SELECT count(*) FROM code_files WHERE project_id=?", (pid,)),
                symbols=one("SELECT count(*) FROM code_symbols WHERE project_id=?", (pid,)),
                chunks=one("SELECT count(*) FROM code_chunks WHERE project_id=?", (pid,)),
            )
        return dict(project=dict(row) if row else None, counts=counts, commits=commits,
                    settings=self.settings(pid), retained="hashes, line ranges and "
                    "identifier terms only; no file contents, credentials or logs")

    def forget(self, pid, *, scope="all"):
        """Delete stored knowledge. `scope` is all, code, experiences or decisions."""
        _require(scope in ("all", "code", "experiences", "decisions", "runs"),
                 "Unknown deletion scope")
        with self._transaction() as db:
            removed = 0
            if scope in ("all", "code"):
                removed += db.execute("DELETE FROM code_files WHERE project_id=?",
                                      (pid,)).rowcount
            if scope in ("all", "experiences"):
                removed += db.execute("DELETE FROM experiences WHERE project_id=?",
                                      (pid,)).rowcount
            if scope in ("all", "decisions"):
                removed += db.execute("DELETE FROM decisions WHERE project_id=?",
                                      (pid,)).rowcount
            if scope in ("all", "runs"):
                removed += db.execute("DELETE FROM task_runs WHERE project_id=?",
                                      (pid,)).rowcount
            if scope == "all":
                removed += db.execute("DELETE FROM repo_sessions WHERE project_id=?",
                                      (pid,)).rowcount
                db.execute("DELETE FROM projects WHERE project_id=?", (pid,))
        return removed

    def _prune(self, db):
        """Drop expired sessions and anything past its project retention window."""
        now = _now()
        total = db.execute("DELETE FROM repo_sessions WHERE expires_at<?", (now,)).rowcount
        for row in db.execute("SELECT project_id,retention_days FROM settings").fetchall():
            cutoff = now - row["retention_days"] * 86_400_000
            total += db.execute("""DELETE FROM task_runs WHERE project_id=? AND
                finished_at IS NOT NULL AND updated_at<?""", (row["project_id"], cutoff)).rowcount
            total += db.execute("""DELETE FROM experiences WHERE project_id=? AND created_at<?
                AND verified=0""", (row["project_id"], cutoff)).rowcount
            total += db.execute("DELETE FROM decisions WHERE project_id=? AND created_at<?",
                                (row["project_id"], cutoff)).rowcount
        return total

    def prune(self):
        with self._transaction() as db:
            return self._prune(db)
