"""Real history and planner, synthetic provider and Docker boundaries."""
import json
from unittest.mock import Mock

import pytest

from codeguard.modules import safe_fix
from codeguard.modules.command_guard import CommandGuard
from test_llm import config, reply
from test_sandbox_guard import local

BAD = "if True\n    pass"
GOOD = "if True:\n    pass"
INVALID = "INVALID line 1"


def response(**extra):
    return reply(content=json.dumps({"cause": "Missing colon", "code": GOOD, **extra}))


@pytest.fixture
def setup(local, monkeypatch):
    check = Mock(side_effect=[INVALID, "VALID"])
    monkeypatch.setattr(safe_fix, "check", check)
    send = Mock(return_value=response())
    guard = CommandGuard(config(max_calls=5), send=send)

    def run(source=BAD, approvals=(True,)*10, client=guard):
        return safe_fix.run_fix(source, "English", local, client,
                                 confirm=Mock(side_effect=approvals), emit=Mock())
    return run, send, check, guard


@pytest.mark.parametrize("source", ["password='fake'", "sk-demo_fake_key", "a"*1801, "", "\0"])
def test_private(setup, source):
    run, send, check, _ = setup
    assert run(source).status == "DENIED"
    assert not send.called and not check.called


@pytest.mark.parametrize("approvals,count", [([False], 0), ([True, False], 1),
                                             ([True, "yes"], 1)])
def test_decline(setup, approvals, count):
    run, send, check, _ = setup
    assert run(approvals=approvals).status == "CANCELLED"
    assert not send.called and check.call_count == count


@pytest.mark.parametrize("result", ["VALID", "TIMEOUT", "CLEANUP_UNKNOWN container", "UNAVAILABLE"])
def test_stop(setup, result):
    run, send, check, _ = setup
    check.side_effect = [result]
    assert run().status == ("SUCCESS" if result == "VALID" else "INCONCLUSIVE")
    assert not send.called


def test_limit(setup):
    run, send, check, _ = setup
    check.side_effect = [INVALID]*4
    assert run().status == "FAILED"
    assert send.call_count == 3 and check.call_count == 4


def test_shared_budget(setup):
    run, send, check, _ = setup
    guard = CommandGuard(config(max_calls=1), send=send)
    check.side_effect = [INVALID]*2
    assert run(client=guard).status == "BUDGET_EXHAUSTED"
    assert guard.ask("git status").status == "BUDGET_EXHAUSTED"
    assert send.call_count == 1


@pytest.mark.parametrize("payload", [response(tool="git"), response(code="password='fake'"),
                                      reply(content="no"), reply(total_tokens=999)])
def test_invalid_response(setup, payload):
    run, send, check, _ = setup
    send.return_value = payload
    assert run().status == "INCONCLUSIVE"
    assert check.call_count == send.call_count == 1


@pytest.mark.parametrize("language", ["Hindi", "Hinglish", "English"])
@pytest.mark.parametrize("accept", [True, False])
@pytest.mark.parametrize("mode", ["fix", "autofix"])
def test_dashboard(local, setup, language, accept, mode):
    pytest.importorskip("httpx")
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from dashboard.server import create_app, ORIGIN
    _, send, check, guard = setup
    with TestClient(create_app(local, "test", guard), base_url=ORIGIN) as client:
        with client.websocket_connect("ws://127.0.0.1:8765/turn", headers={"origin": ORIGIN}) as ws:
            ws.send_text("test")
            ws.send_json(dict(mode=mode, text=BAD, language=language))
            reviews = []
            while True:
                frame = ws.receive_json()
                if "activity" in frame:
                    continue
                if "preview" not in frame:
                    break
                reviews.append(frame["preview"])
                ws.send_json({"approve": frame["ticket"]} if isinstance(frame["preview"], str) or accept else {"cancel": True})
            assert frame["status"] == ("SUCCESS" if accept else "CANCELLED")
            assert len(reviews) == (2 if mode == "autofix" else 4)
            assert "OpenAI" in reviews[0 if mode == "autofix" else 1] and reviews[-1]["code"] == GOOD
            assert reviews[-1]["rows"][0][0] == "replace"
        rows = client.get("/api/state", headers={"Authorization":"Bearer test"}).json()["rows"]
        assert "if True" not in str(rows) and "Missing colon" not in str(rows)
        kinds = [event["kind"] for event in rows[0]["events"]]
        assert ("AUTOFIX_APPROVED" in kinds) == (mode == "autofix")
        assert "USAGE" in kinds and ("FIX_ACCEPTED" if accept else "FIX_REJECTED") in kinds
        assert language in send.call_args.args[1].decode()
        assert check.call_args.args[0] == GOOD


@pytest.mark.parametrize("limits", [{"max_tokens": 50}, {"max_micros": 1}])
def test_reservation(setup, limits):
    run, send, _, _ = setup
    assert run(client=CommandGuard(config(**limits), send=send)).status == "BUDGET_EXHAUSTED"
    send.assert_not_called()


def test_retry_requires_new_consent(setup):
    run, send, check, _ = setup
    check.side_effect = [INVALID, INVALID]
    assert run(approvals=[True, True, True, False]).status == "CANCELLED"
    assert send.call_count == 1


def test_retry_success(setup):
    run, send, check, _ = setup
    send.side_effect = [response(code="if True"), response()]
    check.side_effect = [INVALID, INVALID, "VALID"]
    assert run().status == "SUCCESS"
    assert [call.args[0] for call in check.call_args_list] == [BAD, "if True", GOOD]
    assert all(json.loads(call.args[1])["messages"][1]["content"] == BAD
               for call in send.call_args_list)


def test_expired(setup, monkeypatch):
    run, send, check, _ = setup
    monkeypatch.setattr(safe_fix, "monotonic", Mock(side_effect=[0, 1, 301]))
    assert run().status == "BUDGET_EXHAUSTED"
    assert check.call_count == 1 and not send.called


@pytest.mark.parametrize("automatic", [False, True])
def test_live_fix(tmp_path, automatic):
    import os
    from codeguard.core.orchestrator import Orchestrator
    if os.getenv("CODEGUARD_DOCKER_TEST") != "1":
        pytest.skip("opt-in Windows Docker Desktop")
    root = tmp_path / "repo"
    root.mkdir()
    controller = Orchestrator(root, directory=tmp_path / "private")
    guard = CommandGuard(config(), send=Mock(return_value=response()))
    result = safe_fix.run_fix(BAD, "English", controller, guard,
                              confirm=lambda _: True, emit=Mock(), automatic=automatic)
    assert result.status == "SUCCESS" and "Accepted" in result.reason
    assert not list(root.iterdir())


@pytest.fixture
def auto(local, setup):
    def start(answers=(True, True), guard=setup[3]):
        review = Mock(side_effect=answers)
        outcome = safe_fix.run_fix(BAD, "Hindi", local, guard, confirm=review,
                                    emit=Mock(), automatic=True)
        return outcome, review
    return start


@pytest.mark.parametrize("decision", [False, None, 1, "approve"])
def test_auto_no_consent(auto, setup, decision):
    outcome, review = auto([decision])
    assert outcome.status == "CANCELLED"
    assert BAD in review.call_args.args[0] and "OpenAI" in review.call_args.args[0]
    assert not setup[1].called and not setup[2].called


@pytest.mark.parametrize("accepted", [True, False])
def test_auto_retry(auto, setup, accepted):
    _, send, check, _ = setup
    send.side_effect = [response(code="if True:"), response()]
    check.side_effect = [INVALID, "INVALID line 2", "VALID"]
    outcome, review = auto([True, accepted])
    assert outcome.status == ("SUCCESS" if accepted else "CANCELLED")
    assert review.call_count == 2 and review.call_args.args[0]["code"] == GOOD
    assert send.call_count == 2 and check.call_count == 3
    messages = json.loads(send.call_args.args[1])["messages"]
    assert "candidate failed near line 2" in messages[0]["content"]
    assert messages[1]["content"] == BAD


def test_auto_repeated(auto, setup):
    setup[1].return_value = response(code=BAD)
    assert auto()[0].status == "FAILED"
    assert setup[2].call_count == setup[1].call_count == 1


def test_auto_limit(auto, setup):
    setup[1].side_effect = [response(code=f"x{i} =") for i in range(3)]
    setup[2].side_effect = [INVALID]*4
    outcome, review = auto()
    assert outcome.status == "FAILED" and review.call_count == 1
    assert setup[1].call_count == 3 and setup[2].call_count == 4


@pytest.mark.parametrize("state", ["VALID", "TIMEOUT", "CLEANUP_UNKNOWN test", "UNAVAILABLE"])
def test_auto_local(auto, setup, state):
    setup[2].side_effect = [state]
    outcome, review = auto()
    assert outcome.status == ("SUCCESS" if state == "VALID" else "INCONCLUSIVE")
    assert review.call_count == 1 and not setup[1].called


def test_auto_cloud_disabled(auto, setup):
    outcome, review = auto(guard=None)
    assert "No cloud transfer" in review.call_args.args[0]
    assert outcome.status == "DENIED" and not setup[1].called


def test_auto_image_change(auto, setup, monkeypatch):
    def changed(*args):
        monkeypatch.setenv("CODEGUARD_SANDBOX_IMAGE", "sha256:"+"b"*64)
        return INVALID
    setup[2].side_effect = changed
    assert auto()[0].status == "DENIED" and not setup[1].called


def test_auto_budget(auto, setup):
    guard = CommandGuard(config(max_calls=1), send=setup[1])
    setup[2].side_effect = [INVALID, INVALID]
    assert auto(guard=guard)[0].status == "BUDGET_EXHAUSTED"
    assert setup[1].call_count == 1
