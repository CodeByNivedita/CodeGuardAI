"""History integration tests use only temporary project and database paths."""
import os
import sqlite3
from contextlib import closing

import pytest
from pydantic import ValidationError

from codeguard.schemas.actions import ResolvedAction
from codeguard.schemas.results import ExecutionResult, PolicyDecision
from codeguard.storage import AuditEvent, HistoryError, HistoryStore, Usage
from codeguard.storage import history

SECRET = "sk-synthetic_secret_32456"


@pytest.fixture
def store(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    h = HistoryStore(project, directory=tmp_path / "private")
    h.migrate()
    return h


def policy(h, sid, decision="ALLOW", rule=None):
    action = ResolvedAction(action_id=SECRET, operation="git_status", adapter_id="git",
                            arguments=(SECRET,), canonical_scope=SECRET, action_digest="a"*64)
    p = PolicyDecision(decision=decision, rule_id=rule or (
        "CG-POL-ALLOW-001" if decision == "ALLOW" else "CG-POL-001"),
        explanation=SECRET, policy_hash="b"*64)
    h.record_policy(sid, action, p, approval_reference=SECRET)


def result(status="SUCCESS"):
    return ExecutionResult(action_id=SECRET, exit_code=0 if status == "SUCCESS" else None,
                           stdout=SECRET, stderr="\x1b[31m" + SECRET, duration_ms=21,
                           timed_out=status == "TIMEOUT", status=status)


def test_roundtrip(store):
    sid = store.start_session()
    policy(store, sid)
    store.record_result(sid, result())
    usage = Usage(input_tokens=3, output_tokens=5, cost_usd_micros=1)
    store.append_event(AuditEvent(session_id=sid, kind="USAGE", usage=usage))
    store.finish_session(sid, "COMPLETED")
    store.migrate()
    rows = store.list_events(sid)
    assert [r.sequence for r in rows] == list(range(1, 6))
    assert [r.kind for r in rows] == ["START", "POLICY", "RESULT", "USAGE", "END"]
    assert rows[1].action_key == rows[2].action_key
    assert rows[1].status is None and rows[2].status == "SUCCESS"
    assert rows[2].duration_ms == 21 and rows[2].exit_code == 0
    assert rows[3].usage == usage
    assert store.list_events(sid, limit=1, offset=2) == [rows[2]]
    assert store.list_sessions(status="COMPLETED")[0].session_id == sid
    assert SECRET not in "".join(r.model_dump_json() for r in rows)
    for path in store.directory.iterdir():
        assert SECRET.encode() not in path.read_bytes()


@pytest.mark.parametrize("decision", ["DENY", "REQUIRE_APPROVAL"])
def test_no_execution(store, decision):
    sid = store.start_session()
    policy(store, sid, decision)
    with pytest.raises(HistoryError):
        store.record_result(sid, result())
    with pytest.raises(HistoryError):
        store.finish_session(sid, "COMPLETED")
    store.finish_session(sid, "DENIED")
    assert not store.list_events(sid, kind="RESULT")


def test_timeout(store):
    sid = store.start_session()
    policy(store, sid)
    store.record_result(sid, result("TIMEOUT"))
    event, = store.list_events(sid, kind="RESULT")
    assert event.timed_out and event.exit_code is None
    with pytest.raises(HistoryError):
        store.record_result(sid, result())
    store.finish_session(sid, "FAILED")


def test_recovery(store):
    sid = store.start_session()
    store.migrate()
    with pytest.raises(HistoryError):
        store.start_session()
    with pytest.raises(HistoryError):
        store.delete_session(sid)
    store.recover_interrupted(sid)
    with pytest.raises(HistoryError):
        policy(store, sid)
    assert store.list_sessions(status="INTERRUPTED")[0].session_id == sid
    assert store.start_session() != sid


def test_invalid(store):
    sid = store.start_session()
    with pytest.raises(HistoryError):
        policy(store, sid, rule=SECRET)
    with pytest.raises(HistoryError):
        store.record_result(sid, result())
    with pytest.raises(ValidationError):
        AuditEvent(session_id=sid, kind="CHECKPOINT", nonce=SECRET)
    with pytest.raises(HistoryError):
        store.append_event(AuditEvent(session_id=sid, kind="USAGE"))
    assert len(store.list_events(sid)) == 1


def test_atomic_failure(store, monkeypatch):
    sid = store.start_session()
    with monkeypatch.context() as m:
        def fail(*args):
            raise sqlite3.OperationalError(SECRET)
        m.setattr(store, "_event", fail)
        with pytest.raises(HistoryError) as err:
            policy(store, sid)
        assert SECRET not in str(err.value)
    policy(store, sid)
    assert len(store.list_events(sid)) == 2


@pytest.mark.parametrize("args", [{"limit": 0}, {"limit": True}, {"limit": 201},
                                   {"offset": -1}, {"status": "' OR 1=1"}])
def test_bounds(store, args):
    with pytest.raises(HistoryError):
        store.list_sessions(**args)


def test_retention(store, monkeypatch):
    start = history._now()
    sid = store.start_session()
    store.finish_session(sid, "CANCELLED")
    active = store.start_session()
    monkeypatch.setattr(history, "_now", lambda: start + 31 * 86400000)
    assert store.prune() == 1
    assert [s.session_id for s in store.list_sessions()] == [active]


def test_project_and_delete(store, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    second = HistoryStore(other, directory=store.directory)
    sid = store.start_session()
    policy(store, sid)
    store.record_result(sid, result())
    store.finish_session(sid, "COMPLETED")
    assert not second.list_sessions()
    with pytest.raises(HistoryError):
        second.delete_session(sid)
    store.delete_session(sid)
    with closing(sqlite3.connect(store.directory / "history.db")) as db:
        for table in ("sessions", "actions", "policy_decisions", "executions", "events"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_future_version(store):
    with closing(sqlite3.connect(store.directory / "history.db")) as db:
        db.execute("PRAGMA user_version=99")
    with pytest.raises(HistoryError):
        store.migrate()


def test_migration_rollback(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    h = HistoryStore(root, directory=tmp_path / "db")
    with monkeypatch.context() as m:
        m.setattr(history, "_SCHEMA", history._SCHEMA + ("invalid sql",))
        with pytest.raises(HistoryError):
            h.migrate()
    h.migrate()
    assert h.list_sessions() == []


def test_outside_and_unavailable(store):
    with pytest.raises(HistoryError):
        HistoryStore(store.project, directory=store.project / "data").migrate()
    assert not (store.project / "data").exists()
    (store.directory / "history.db").unlink()
    with pytest.raises(HistoryError):
        store.start_session()


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_private(store):
    path = store.directory / "history.db"
    assert path.stat().st_mode & 0o077 == 0
    path.chmod(0o644)
    with pytest.raises(HistoryError):
        store.list_sessions()


def test_hardlink(store, tmp_path):
    os.link(store.directory / "history.db", tmp_path / "copy")
    with pytest.raises(HistoryError):
        store.migrate()


@pytest.mark.skipif(os.name != "nt", reason="Windows ACL validation")
def test_windows_rejects_unrestricted_folder(store, tmp_path):
    # A normal folder inheriting the test parent's multi-principal ACL
    # must not be accepted as a private database directory.
    ordinary = tmp_path / "ordinary"
    ordinary.mkdir()
    try:
        history._windows_private(ordinary)
    except HistoryError:
        with pytest.raises(HistoryError):
            HistoryStore(store.project, directory=ordinary).migrate()
        assert not (ordinary / "history.db").exists()
    else:
        pytest.skip("Parent already grants access only to this user")
