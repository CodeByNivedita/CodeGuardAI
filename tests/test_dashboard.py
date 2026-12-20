"""Loopback API tests with real local storage, no network provider or Git process."""
import pytest
from unittest.mock import Mock

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from dashboard.server import create_app, ORIGIN
from test_orchestrator import service, configured, dispatch
from test_llm import config, reply
from codeguard.modules.command_guard import CommandGuard

AUTH = {"Authorization": "Bearer test"}
ORIG = {"origin": ORIGIN}


@pytest.fixture
def client(configured):
    send = Mock(return_value=reply())
    with TestClient(create_app(configured, "test", CommandGuard(config(), send=send)),
                    base_url=ORIGIN) as c:
        yield c


def test_state(client):
    assert client.get("/api/state").status_code == 403
    assert client.get("/api/state", headers={**AUTH, "host": "other"}).status_code == 403
    assert client.get("/api/state", headers={**AUTH, "origin": "http://other"}).status_code == 403
    response = client.get("/api/state", headers=AUTH)
    assert response.json()["rows"] == []
    assert response.json()["policy"]["git status"][0] == "ALLOW"
    assert "runtime.json" not in response.text


def test_origin(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("ws://127.0.0.1:8765/turn", headers={"origin": "https://other"}):
            pass


@pytest.mark.parametrize("key,body", [("wrong", {"mode": "status"}),
    ("test", {"mode": "status", "approved": True}), ("test", {"mode": "push"}),
    ("test", {"mode": "do", "text": "A"*257})])
def test_invalid(client, configured, key, body):
    with client.websocket_connect("ws://127.0.0.1:8765/turn", headers=ORIG) as ws:
        ws.send_text(key)
        ws.send_json(body)
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    assert not configured.history()


@pytest.mark.parametrize("mode", ["branch", "status"])
def test_local(client, dispatch, mode):
    with client.websocket_connect("ws://127.0.0.1:8765/turn", headers=ORIG) as ws:
        ws.send_text("test")
        ws.send_json({"mode": mode})
        plan = ws.receive_json()
        assert "git " in plan["preview"]
        ws.send_json({"approve": plan["ticket"]})
        result = ws.receive_json()
        assert result["status"] == "SUCCESS"
        assert "demoSecret123" not in str(result)
    dispatch.assert_called_once()
    assert client.get("/api/state", headers=AUTH).json()["rows"][0]["status"] == "COMPLETED"


def test_consent_and_budget(client, dispatch):
    for consent, expected in [(False,"DENIED"), (True,"SUCCESS"), (True,"SUCCESS"),
                              (True,"SUCCESS"), (True,"BUDGET_EXHAUSTED")]:
        with client.websocket_connect("ws://127.0.0.1:8765/turn", headers=ORIG) as ws:
            ws.send_text("test")
            ws.send_json({"mode":"ask","text":"git status","cloud":consent})
            assert ws.receive_json()["status"] == expected
    dispatch.assert_not_called()


def test_forged_and_replayed(client, dispatch):
    old = "invalid"
    for _ in range(2):
        with client.websocket_connect("ws://127.0.0.1:8765/turn", headers=ORIG) as ws:
            ws.send_text("test")
            ws.send_json({"mode":"do","text":"git status","cloud":True})
            plan = ws.receive_json()
            ws.send_json({"approve": old})
            old = plan["ticket"]
            assert ws.receive_json()["status"] == "APPROVAL_DECLINED"
    dispatch.assert_not_called()
    assert "USAGE" in client.get("/api/state", headers=AUTH).text
