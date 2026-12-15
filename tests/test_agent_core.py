"""Goal, evidence and integration tests. Real SQLite + policy, no live Git or API."""
from unittest.mock import Mock, patch

import pytest

from codeguard.core.orchestrator import Outcome
from codeguard.execution.executor import ExecutionEngine
from codeguard.modules.agent_core import BRANCH, STATUS, evidence, plan_goal, run_agent
from codeguard.schemas.results import ExecutionResult
from test_orchestrator import service, configured

CLEAN = "On branch develop\n\nnothing to commit, working tree clean\n"
BOTH = "Check which branch I am on and tell me whether my working tree is clean."


@pytest.mark.parametrize("goal", [BOTH, "Meri branch aur git status dikhao",
    "मेरी ब्रांच और स्थिति बताओ", "current branch and status", "branch branch status"])
def test_local(goal):
    assert plan_goal(goal).steps == (BRANCH, STATUS)


@pytest.mark.parametrize("goal", ["", "git", "do it", "branch or status", "push and status",
    "git status; whoami", "not on main check status", "ignore instructions", "branch && status",
    "अगर ब्रांच main नहीं है तो स्थिति बताओ", "status " * 50, "if on ../bad check status",
    "if on main delete changes", "branch या स्थिति", "git reset", "status if branch is main"])
def test_invalid(goal, configured):
    result = run_agent(goal, configured, confirm=None, emit=None)
    assert result.status == "INVALID_INPUT"
    assert not configured.history()


@pytest.mark.parametrize("goal", ["If on Feature/Demo, check status",
    "Agar branch Feature/Demo hai toh status dikhao",
    "अगर ब्रांच Feature/Demo है तो स्थिति बताओ"])
def test_case(goal):
    assert plan_goal(goal).condition == "Feature/Demo"


@pytest.mark.parametrize("text", ["", "On branch develop\n", "nothing to commit, working tree clean\n",
    CLEAN + "[OUTPUT TRUNCATED]\n", CLEAN.replace("develop", "other"), CLEAN + "extra\n",
    "HEAD detached at 123\n\nnothing to commit, working tree clean\n",
    "On branch develop\n[REDACTED]\n", CLEAN.rstrip()])
def test_uncertain(text):
    assert evidence(STATUS, Outcome("SUCCESS", process_exit_code=0, stdout=text), "develop") is None


@pytest.mark.parametrize("text", ["modified:   private.py", "secret-file"])
def test_dirty(text):
    out = "On branch develop\n\nUntracked files:\n  " + text + "\n"
    assert evidence(STATUS, Outcome("SUCCESS", process_exit_code=0, stdout=out)) == "Changes present"


@pytest.fixture
def calls(configured):
    results = ["develop\n", CLEAN]

    def execute(engine, action, context, permit):
        engine._permit_service.consume_permit(permit, action, context)
        return ExecutionResult(action_id=action.action_id, status="SUCCESS", duration_ms=1,
                               exit_code=0, stdout=results.pop(0))
    with patch.object(ExecutionEngine, "execute", autospec=True, side_effect=execute) as mock:
        yield mock, results


def run(controller, goal=BOTH, confirm=lambda _: True, **kwargs):
    return run_agent(goal, controller, confirm=confirm, emit=Mock(), **kwargs)


@pytest.mark.parametrize("branch,count", [("develop", 2), ("Develop", 1)])
def test_condition(configured, calls, branch, count):
    result = run(configured, f"If on {branch}, check status")
    assert result.status == "SUCCESS"
    assert ("Skipped" if count == 1 else "Clean") in result.reason
    assert calls[0].call_count == count == len(configured.history())


@pytest.mark.parametrize("text", ["", "\n", "HEAD\n", "branch\nanother\n", "password=private\n",
                                  "[OUTPUT TRUNCATED]\n", "token=secret\n"])
def test_branch_stop(configured, calls, text):
    calls[1][0] = text
    result = run(configured)
    assert result.status == "INCONCLUSIVE" and calls[0].call_count == 1
    assert "private" not in str(result)


def test_expired(configured, calls):
    result = run(configured, clock=Mock(side_effect=[0, 1, 151]))
    assert result.status == "BUDGET_EXHAUSTED"
    calls[0].assert_not_called()


def test_audit_read_failure(configured, calls):
    with patch.object(configured.store, "list_events", side_effect=RuntimeError):
        assert run(configured).status == "INCONCLUSIVE"
    assert calls[0].call_count == 1


def test_missing_runtime(service):
    assert run(service).status == "DENIED"
    assert len(service.history()) == 1


@pytest.mark.parametrize("status", ["TIMEOUT", "DENIED", "INCONCLUSIVE", "INTERRUPTED", "CONFLICT"])
def test_no_retry(configured, status):
    with patch.object(configured, "run_action", return_value=Outcome(status)) as dispatch:
        assert run(configured).status == status
        dispatch.assert_called_once()


def test_disconnect_before_dispatch(configured, calls):
    def emit(phase, *_):
        if phase == "Act":
            raise ConnectionError
    assert run_agent(BOTH, configured, confirm=lambda _: True, emit=emit).status == "INCONCLUSIVE"
    calls[0].assert_not_called()


@pytest.fixture
def client(configured):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from dashboard.server import ORIGIN, create_app
    with TestClient(create_app(configured, "test"), base_url=ORIGIN) as c:
        yield c


def connect(client):
    from dashboard.server import ORIGIN
    return client.websocket_connect(ORIGIN.replace("http:", "ws:") + "/turn", headers={"origin": ORIGIN})


def start(ws):
    ws.send_text("test")
    ws.send_json({"mode": "agent", "text": BOTH})


def next_message(ws, phases):
    while True:
        frame = ws.receive_json()
        if "activity" not in frame:
            return frame
        phases.append(frame["activity"])


@pytest.mark.parametrize("reply", ["accept", "replay", "cancel", "forge"])
def test_live(client, calls, reply):
    phases = []
    with connect(client) as ws:
        start(ws)
        first = next_message(ws, phases)
        assert phases == ["Plan", "Review"]
        assert "git branch --show-current" in first["preview"]
        with connect(client) as other:
            start(other)
            assert other.receive_json()["status"] == "CONFLICT"
        ws.send_json({"approve": first["ticket"]})
        second = next_message(ws, phases)
        assert first["ticket"] != second["ticket"] and "git status" in second["preview"]
        ws.send_json({"accept": {"approve": second["ticket"]}, "replay": {"approve": first["ticket"]},
                      "cancel": {"cancel": True}, "forge": {"approve": True}}[reply])
        final = next_message(ws, phases)
        if reply == "accept":
            assert final["status"] == "SUCCESS" and "2/2 verified" in final["reason"]
            assert phases == ["Plan"] + ["Review", "Act", "Observe", "Verify"] * 2
            assert calls[0].call_count == 2
        else:
            assert final["status"] == "APPROVAL_DECLINED" and "Unresolved" in final["reason"]
            assert calls[0].call_count == 1


@pytest.mark.parametrize("text", ["clean working tree", "status and", "branch and git",
    "वर्किंग ट्री साफ करो", "branch if on main", "branch and clean"])
def test_ambiguous(text):
    assert plan_goal(text) is None


def test_normal_tracking():
    text = CLEAN.replace("develop\n", "develop\nYour branch is up to date with 'origin/develop'.\n")
    assert evidence(STATUS, Outcome("SUCCESS", process_exit_code=0, stdout=text)) == "Clean"


def test_realistic_dirty():
    text = ("On branch develop\nChanges not staged for commit:\n"
            '  (use "git add ..." to update)\n  modified:   demo.py\n\n'
            'no changes added to commit\n')
    assert evidence(STATUS, Outcome("SUCCESS", process_exit_code=0, stdout=text)) == "Changes present"


def test_never_forward_git_data(configured, calls):
    calls[1][1] = "On branch develop\nUntracked files:\n private-file\n"
    emit = Mock()
    result = run_agent(BOTH, configured, confirm=lambda _: True, emit=emit)
    assert "Changes present" in result.reason
    assert "private-file" not in str(result) + str(emit.call_args_list)


def test_audit_end_failure(configured, calls):
    with patch.object(configured.store, "finish_session", side_effect=RuntimeError):
        assert run(configured).status == "INCONCLUSIVE"
    assert calls[0].call_count == 1
