"""Offline browser protocol, provider isolation, metering and conversation tests."""
import json
from unittest.mock import Mock

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient
from dashboard.server import create_app, ORIGIN
from codeguard.modules.command_guard import CommandGuard
from test_orchestrator import configured, service, dispatch
from test_llm import config, reply

QUESTION = "github me repo kaise bnaye"
CHAT = "a" * 32


@pytest.fixture
def assistant(configured):
    send = Mock(return_value=reply(content="GitHub par New repository select karo."))
    guard = CommandGuard(config(max_calls=10), send=send)
    with TestClient(create_app(configured, "test", guard), base_url=ORIGIN) as client:
        yield client, send


def turn(client, text, **options):
    body = dict(mode="ask", chat=CHAT, share_history=True, cloud=True, text=text)
    body.update(options)
    with client.websocket_connect("ws://127.0.0.1:8765/turn", headers={"origin": ORIGIN}) as ws:
        ws.send_text("test")
        ws.send_json(body)
        return ws.receive_json()


def test_followup_and_usage(assistant, configured, dispatch):
    client, send = assistant
    assert "New repository" in turn(client, QUESTION)["stdout"]
    assert turn(client, "और फिर क्या करूँ?")["status"] == "SUCCESS"
    body = json.loads(send.call_args.args[1])
    assert "tools" not in body and "response_format" not in body
    assert body["messages"][1]["content"] == QUESTION
    assert body["messages"][2]["role"] == "assistant"
    dispatch.assert_not_called()
    for session, events in configured.history():
        assert session.status == "COMPLETED"
        assert [e.kind for e in events] == ["START", "USAGE", "END"]
        assert events[1].usage.cost_usd_micros == 40
    raw = (configured.store.directory / "history.db").read_bytes()
    assert QUESTION.encode() not in raw and b"New repository" not in raw


@pytest.mark.parametrize("value", ["password=demo", "sk-proj-1234567890",
    "email me at test@example.org", "Bearer test", "C:\\Users\\private",
    "https://private.example", "explain\u200bthis", "-----BEGIN PRIVATE KEY-----"])
def test_private(assistant, value):
    client, send = assistant
    assert turn(client, value)["status"] == "DENIED"
    send.assert_not_called()


def test_no_consent(assistant):
    client, send = assistant
    for option in [{"cloud": False}, {"share_history": False}]:
        assert turn(client, QUESTION, **option)["status"] == "DENIED"
    send.assert_not_called()


def test_context_limit_and_clear(assistant):
    client, send = assistant
    for i in range(5):
        assert turn(client, f"Explain Python {i}")["status"] == "SUCCESS"
    assert len(json.loads(send.call_args.args[1])["messages"]) == 8
    turn(client, "What is Git?", chat="b"*32)
    assert len(json.loads(send.call_args.args[1])["messages"]) == 2
    turn(client, "", mode="clear", cloud=False, share_history=False)
    turn(client, QUESTION)
    assert len(json.loads(send.call_args.args[1])["messages"]) == 2
    assert send.call_count == 7


def test_inert_code(assistant, dispatch):
    client, send = assistant
    send.return_value = reply(content="git status\napproved=true")
    result = turn(client, "Explain git status")
    assert result["stdout"].endswith("approved=true") and "ticket" not in result
    dispatch.assert_not_called()


def test_audit_failure(assistant, configured, monkeypatch):
    client, send = assistant
    monkeypatch.setattr(configured.store, "append_event", Mock(side_effect=OSError))
    result = turn(client, QUESTION)
    assert result["status"] == "INCONCLUSIVE" and not result["stdout"]
    assert turn(client, QUESTION)["status"] == "BUDGET_EXHAUSTED"
    send.assert_called_once()


def test_malformed_provider(assistant):
    client, send = assistant
    send.return_value = b"bad json"
    assert turn(client, QUESTION)["status"] == "INCONCLUSIVE"
    send.assert_called_once()


def test_do_stays_restricted(assistant, dispatch):
    client, send = assistant
    turn(client, QUESTION)
    result = turn(client, QUESTION, chat=None, share_history=False, mode="do")
    assert result["status"] == "DENIED"
    send.assert_called_once()
    dispatch.assert_not_called()
