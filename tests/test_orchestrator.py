"""Exercise the real registry, policy, permits and SQLite with a controlled executor."""
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from codeguard.cli import app
from codeguard.core.orchestrator import Orchestrator, Outcome
from codeguard.execution.dependencies import compute_dependency_digest
from codeguard.execution.executor import ExecutionEngine
from codeguard.schemas.results import ExecutionResult, PolicyDecision
from codeguard.security.permits import PermitError, PermitService

STATUS = ["git", "status"]
BRANCH = ["git", "branch", "--show-current"]


@pytest.fixture
def service(tmp_path, monkeypatch):
    project = tmp_path / "project"
    git = project / ".git"
    (git / "objects").mkdir(parents=True)
    (git / "refs").mkdir()
    (git / "HEAD").write_text("ref: refs/heads/develop\n", encoding="ascii")
    (git / "config").write_text("[core]\nrepositoryformatversion = 0\nbare = false\n",
                                encoding="ascii")
    monkeypatch.chdir(project)
    svc = Orchestrator(project.resolve(), directory=tmp_path / "private")
    svc.store.migrate()
    monkeypatch.setattr("codeguard.cli.Orchestrator", lambda root: svc)
    return svc


def provision(svc, exe, digest, pins, expected):
    assert compute_dependency_digest(pins) == expected
    policy = dict(schema_version=1, policy_version="1.0.0", default_decision="DENY",
                  allowed_operations=["git_status", "current_branch"],
                  trusted_roots=[str(svc.root)], trusted_git_executable=str(exe),
                  trusted_git_sha256=digest, trusted_git_dependencies_sha256=expected,
                  permit_ttl_seconds=30)
    path = svc.store.directory / "runtime.json"
    path.write_text(json.dumps(dict(policy=policy, dependencies=pins)), encoding="utf-8")
    if os.name != "nt":
        path.chmod(0o600)
    return path


@pytest.fixture
def configured(service, tmp_path):
    exe = tmp_path / "runtime" / "git.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"synthetic-git-executable")
    pins = {"example.dll": "a" * 64}
    provision(service, exe.resolve(), hashlib.sha256(exe.read_bytes()).hexdigest(),
              pins, compute_dependency_digest(pins))
    return service


def invoke(*args):
    return CliRunner().invoke(app, list(args))


@pytest.fixture
def dispatch(configured):
    def fake(engine, action, context, permit):
        session, events = configured.history()[0]
        assert session.status == "CREATED"
        assert [e.kind for e in events] == ["START", "POLICY"]
        engine._permit_service.consume_permit(permit, action, context)
        return ExecutionResult(action_id=action.action_id, status="SUCCESS", duration_ms=7,
                               exit_code=0, stdout="develop\n\x1b[31mhidden\x1b[0m\npassword=demoSecret123")
    with patch.object(ExecutionEngine, "execute", autospec=True, side_effect=fake) as mock:
        yield mock


@pytest.mark.parametrize("argv", [STATUS, BRANCH])
def test_cli_success(configured, dispatch, argv):
    response = invoke("run", "--", *argv)
    assert response.exit_code == 0, response.output
    assert "develop" in response.output and "demoSecret123" not in response.output
    assert "\x1b" not in response.output
    dispatch.assert_called_once()
    session, events = configured.history()[0]
    assert session.status == "COMPLETED"
    assert [e.kind for e in events] == ["START", "POLICY", "RESULT", "END"]
    db = (configured.store.directory / "history.db").read_bytes()
    assert b"demoSecret123" not in db and b"hidden" not in db
    assert dispatch.call_args.args[-1].nonce.encode() not in db
    assert "SUCCESS" in invoke("history", "--status", "COMPLETED").output
    assert "No matching" in invoke("history", "--status", "DENIED").output


@pytest.mark.parametrize("argv,code", [([], 2), (["git", "push", "--force"], 3),
                                       (STATUS + ["--short"], 3), (["cmd", "/c", "dir"], 3),
                                       (["git", "status;secretpayload"], 3)])
def test_reject(configured, dispatch, argv, code):
    response = invoke("run", "--", *argv)
    assert response.exit_code == code, response.output
    dispatch.assert_not_called()
    assert "secretpayload" not in response.output
    assert b"secretpayload" not in (configured.store.directory / "history.db").read_bytes()


def test_policy_and_history(configured, dispatch):
    db = configured.store.directory / "history.db"
    before = db.read_bytes()
    with patch.object(PermitService, "issue_permit") as issue:
        response = invoke("policy")
        assert response.exit_code == 0 and response.output.count("ALLOW ") == 2, response.output
        issue.assert_not_called()
    assert invoke("history").exit_code == 0
    assert invoke("history", "--limit", "0").exit_code == 2
    assert invoke("history", "--status", "BOGUS").exit_code == 2
    assert invoke("--version").exit_code == 0
    assert db.read_bytes() == before
    dispatch.assert_not_called()


@pytest.mark.parametrize("mode", ["missing", "duplicate", "mismatch", "link"])
def test_no_trust(configured, dispatch, mode):
    path = configured.store.directory / "runtime.json"
    other = configured.root / "runtime.json"
    other.write_bytes(path.read_bytes())
    if mode == "duplicate":
        path.write_bytes(b'{"policy":{},'+path.read_bytes()[1:])
    elif mode == "mismatch":
        path.write_bytes(path.read_bytes().replace(b"a"*64, b"b"*64))
    else:
        path.unlink()
        if mode == "link":
            os.link(other, path)
    assert invoke("run", "--", *STATUS).exit_code == 3
    dispatch.assert_not_called()


@pytest.mark.parametrize("decision", ["DENY", "REQUIRE_APPROVAL"])
def test_policy_refusal(configured, dispatch, decision):
    value = PolicyDecision(decision=decision, rule_id="CG-POL-001",
                           explanation="Blocked", policy_hash="a"*64)
    with patch("codeguard.core.orchestrator._evaluate", return_value=value):
        assert configured.run_action(STATUS).exit_code == 3
    dispatch.assert_not_called()
    assert configured.history()[0][1][1].decision == decision


def test_real_policy_denial(configured, dispatch):
    (configured.root / ".git/config").write_text("[core]\nfsmonitor = unsafe\n")
    assert configured.run_action(STATUS).exit_code == 3
    dispatch.assert_not_called()
    assert configured.history()[0][1][1].decision == "DENY"


@pytest.mark.parametrize("method,calls", [("migrate", 0), ("start_session", 0),
                                         ("record_policy", 0), ("record_result", 1),
                                         ("finish_session", 1)])
def test_required_audit(configured, dispatch, method, calls):
    with patch.object(configured.store, method, side_effect=OSError("sensitive")):
        outcome = configured.run_action(STATUS)
    assert outcome.status == "INCONCLUSIVE" and outcome.exit_code == 1
    assert dispatch.call_count == calls
    assert "sensitive" not in repr(outcome) and not outcome.stdout
    if method == "record_result":
        assert configured.history()[0][0].status == "INCONCLUSIVE"


def test_permit_failure(configured, dispatch):
    with patch.object(PermitService, "issue_permit", side_effect=PermitError()):
        assert configured.run_action(STATUS).exit_code == 3
    dispatch.assert_not_called()


def test_interruption(configured, dispatch):
    dispatch.side_effect = KeyboardInterrupt
    assert configured.run_action(STATUS).status == "INTERRUPTED"
    assert configured.history()[0][0].status == "INTERRUPTED"
    sid = configured.store.start_session()
    assert configured.run_action(STATUS).exit_code == 6
    assert configured.store.list_sessions(status="CREATED")[0].session_id == sid
    dispatch.assert_called_once()


@pytest.mark.parametrize("status,code", [("TIMEOUT", 1), ("FAILED", 1), ("CONFLICT", 6),
                                         ("BUDGET_EXHAUSTED", 5), ("DENIED", 3),
                                         ("CANCELLED", 1), ("INVALID_INPUT", 2)])
def test_results(configured, dispatch, status, code):
    dispatch.side_effect = lambda engine, action, *_: ExecutionResult(
        action_id=action.action_id, status=status, duration_ms=2, timed_out=status=="TIMEOUT",
        exit_code=17 if status=="FAILED" else None)
    outcome = configured.run_action(STATUS)
    assert outcome.exit_code == code and outcome.status == status
    assert configured.history()[0][1][2].status == status
    assert Outcome("APPROVAL_DECLINED").exit_code == 4


@pytest.mark.skipif(os.name != "nt", reason="Requires real Windows Git runtime")
def test_windows_orchestrator(service):
    root = Path(os.environ["CODEGUARD_TEST_RUNTIME"])
    assert root.is_absolute()
    pins = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in root.glob("*.dll")
            if not p.is_symlink() and p.stat().st_size <= 128 * 1024 * 1024}
    provision(service, root / "git.exe", os.environ["CODEGUARD_TEST_GIT_SHA256"],
              pins, os.environ["CODEGUARD_TEST_DLL_SHA256"])
    def snapshot():
        return {p: p.read_bytes() if p.is_file() else None for p in service.root.rglob("*")}
    before = snapshot()
    for argv in (STATUS, BRANCH):
        result = invoke("run", "--", *argv)
        assert result.exit_code == 0, result.output
        assert "develop" in result.output
        assert snapshot() == before
    assert len(service.history(status="COMPLETED")) == 2
