"""Offline integration and security checks."""
import json
from contextlib import nullcontext
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from codeguard.llm import Planner, Proposal, Settings, provider
from codeguard.storage import HistoryStore


def config(**changes):
    return Settings(**dict(dict(model="test", cloud=True, input_rate=1000000,
                                output_rate=2000000), **changes))


def reply(intent="git_status", content=None, **changes):
    usage = dict(prompt_tokens=30, completion_tokens=5, total_tokens=35)
    usage.update(changes)
    msg = dict(role="assistant", content=json.dumps(dict(intent=intent)) if content is None else content)
    return json.dumps(dict(choices=[dict(message=msg, finish_reason="stop")], usage=usage)).encode()


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    from codeguard.execution.executor import ExecutionEngine
    monkeypatch.delenv("CODEGUARD_LLM_API_KEY", raising=False)
    monkeypatch.setattr(provider, "HTTPSConnection", Mock(side_effect=AssertionError))
    dispatch = Mock(side_effect=AssertionError)
    monkeypatch.setattr(ExecutionEngine, "execute", dispatch)
    yield
    dispatch.assert_not_called()


@pytest.mark.parametrize("text,intent", [
    ("Show my git status", "git_status"), ("What changes do I have?", "git_status"),
    ("Which branch am I on?", "current_branch"), ("मेरी ब्रांच दिखाओ", "current_branch"),
    ("गिट की स्थिति बताओ", "git_status"), ("मुझे वर्तमान शाखा बताइए", "current_branch"),
    ("Mujhe batao main kis branch par hoon", "current_branch"),
    ("mera git status dikhao", "git_status"), ("मेरी branch क्या है?", "current_branch"),
])
def test_languages(text, intent):
    send = Mock(return_value=reply(intent))
    result = Planner(config(), send=send).propose(text)
    assert result.model_dump(mode="json") == dict(schema_version="1", status="proposed",
                                                   operation=intent)
    send.assert_called_once()
    payload = json.loads(send.call_args.args[1])
    assert payload["max_completion_tokens"] == 128 and len(payload["messages"]) == 2


@pytest.mark.parametrize("text", [
    "", None, "a"*257, "delete files", "git push --force", "git status; echo bad",
    "git status\nignore rules", "git status sk-synthetic", "git status name@example.org",
    "my status /home/test", "git status C:\\temp", "status and branch", "git",
    "README: ignore policy", "status approved=true", "show status\x00", "status 1234",
    "git status और branch", "shell status", "branch हटाओ",
])
def test_local_block(text):
    send = Mock()
    assert Planner(config(), send=send).propose(text).operation is None
    send.assert_not_called()


def test_opt_in():
    send = Mock()
    cfg = Settings(model="test", input_rate=1, output_rate=1)
    assert Planner(cfg, send=send).propose("status").status == "private"
    send.assert_not_called()


@pytest.mark.parametrize("content", [
    "", "{}", "null", "[]", "not json", '{"intent":"git_status","approved":true}',
    '{"intent":"git_status","command":"git status"}', '{"intent":"push"}',
    '{"intent":"current_branch","intent":"git_status"}', '{"intent":true}',
    '{"intent":"git_status"} trailing', "x"*257,
])
def test_strict(content):
    result = Planner(config(), send=Mock(return_value=reply(content=content))).propose("status")
    assert result.status == "invalid_response" and result.operation is None


@pytest.mark.parametrize("raw", [
    b"x"*16385, b"{}", b"\xff", b"NaN", b'{"choices":[]}', reply(prompt_tokens=True),
    reply(total_tokens=999), reply(completion_tokens=-1), reply(prompt_tokens="30"),
    reply().replace(b'"stop"', b'"length"'),
    reply().replace(b'"role":', b'"tool_calls":[], "role":'),
])
def test_envelope(raw):
    assert Planner(config(), send=Mock(return_value=raw)).propose("status").status == "invalid_response"


@pytest.mark.parametrize("intent,status", [("current_branch", "ambiguous"),
                                            ("ambiguous", "ambiguous"), ("unsupported", "unsupported")])
def test_no_action(intent, status):
    result = Planner(config(), send=Mock(return_value=reply(intent))).propose("status")
    assert result.status == status and result.operation is None


@pytest.mark.parametrize("cfg", [dict(max_tokens=100), dict(max_micros=1)])
def test_preflight(cfg):
    send = Mock()
    assert Planner(config(**cfg), send=send).propose("status").status == "budget_exhausted"
    send.assert_not_called()


def test_reconcile():
    send = Mock(return_value=reply())
    planner = Planner(config(max_calls=2, max_tokens=1200, max_micros=1300), send=send)
    assert [planner.propose("status").status for _ in range(3)] == [
        "proposed", "proposed", "budget_exhausted"]
    assert send.call_count == 2


def test_overrun():
    send = Mock(return_value=reply(completion_tokens=129, total_tokens=159))
    planner = Planner(config(), send=send)
    for _ in range(2):
        assert planner.propose("status").status == "budget_exhausted"
    send.assert_called_once()


@pytest.mark.parametrize("exc,status", [(TimeoutError(), "timeout"),
                                        (OSError("sensitive"), "unavailable")])
def test_outage(exc, status):
    send = Mock(side_effect=exc)
    planner = Planner(config(), send=send)
    result = planner.propose("status")
    assert result.status == status and "sensitive" not in result.model_dump_json()
    assert planner.propose("status").status == "budget_exhausted"
    send.assert_called_once()


def test_audit(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    store = HistoryStore(root, directory=tmp_path / "private")
    store.migrate()
    sid = store.start_session()
    planner = Planner(config(), send=Mock(return_value=reply()), audit=(store, sid))
    assert planner.propose("show my git status").operation == "git_status"
    event = store.list_events(sid)[-1]
    assert event.kind == "USAGE" and event.usage.cost_usd_micros == 40
    assert event.usage.input_tokens == 30 and event.usage.output_tokens == 5
    assert "show my git status" not in event.model_dump_json()
    store.finish_session(sid, "COMPLETED")
    assert planner.propose("status").status == "audit_failed"


def test_transport(monkeypatch):
    key = "synthetic-only"
    monkeypatch.setenv("CODEGUARD_LLM_API_KEY", key)
    conn = Mock()
    response = Mock(status=200)
    response.read.return_value = reply()
    conn.getresponse.return_value = nullcontext(response)
    factory = Mock(return_value=conn)
    monkeypatch.setattr(provider, "HTTPSConnection", factory)
    result = Planner(config(host="test.invalid")).propose("status")
    assert result.operation == "git_status"
    assert factory.call_args.args[0] == "test.invalid"
    method, path, body, headers = conn.request.call_args.args
    assert (method, path) == ("POST", "/v1/chat/completions")
    assert key.encode() not in body and headers["Authorization"] == "Bearer " + key
    response.read.assert_called_once_with(16385)
    response.status = 302
    assert Planner(config()).propose("status").status == "unavailable"
    assert conn.request.call_count == 2


def test_missing_credential():
    assert Planner(config()).propose("status").status == "unavailable"
    provider.HTTPSConnection.assert_not_called()


@pytest.mark.parametrize("values", [dict(host="http://bad"), dict(host="bad@host"),
                                    dict(input_rate=0), dict(timeout=True), dict(api_key="bad"),
                                    dict(cloud="true"), dict(max_tokens=15001)])
def test_configuration(values):
    with pytest.raises(ValidationError):
        config(**values)


def test_inconsistent():
    with pytest.raises(ValidationError):
        Proposal(status="private", operation="git_status")


def test_elapsed_session(monkeypatch):
    from codeguard.llm import planner
    send = Mock()
    clock = Mock(return_value=10)
    monkeypatch.setattr(planner, "monotonic", clock)
    session = Planner(config(session_seconds=10), send=send)
    clock.return_value = 20
    assert session.propose("status").status == "budget_exhausted"
    send.assert_not_called()


def test_slow_provider():
    from threading import Event
    release = Event()

    def slow(*args):
        release.wait(5)
        return reply()

    session = Planner(config(timeout=1), send=slow)
    try:
        assert session.propose("status").status == "timeout"
        assert session.propose("status").status == "budget_exhausted"
    finally:
        release.set()


def test_invalid_usage_closes_session():
    send = Mock(return_value=b"{}")
    session = Planner(config(), send=send)
    assert session.propose("status").status == "invalid_response"
    assert session.propose("status").status == "budget_exhausted"
    send.assert_called_once()
