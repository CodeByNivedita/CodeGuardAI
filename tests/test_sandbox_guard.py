import os
import subprocess
import sys
from unittest.mock import Mock

import pytest

from codeguard.execution import sandbox
from codeguard.modules import sandbox_guard as guard
from codeguard.security.sandbox import authorize
from codeguard.core.orchestrator import Orchestrator

IMAGE = "sha256:" + "a"*64
KEY = "CODEGUARD_SANDBOX_IMAGE"


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv(KEY, IMAGE)
    root = tmp_path / "repo"
    root.mkdir()
    return Orchestrator(root, directory=tmp_path / "private")


@pytest.mark.parametrize("source", ["", "  ", "a"*1801, "😀"*1100, "\0", None])
def test_bad_source(local, source):
    with pytest.raises(ValueError):
        authorize(source)


@pytest.mark.parametrize("pin", ["", "python:latest", IMAGE+" ", IMAGE.upper()])
def test_bad_pin(local, monkeypatch, pin):
    monkeypatch.setenv(KEY, pin)
    with pytest.raises(ValueError):
        authorize("pass")


@pytest.mark.parametrize("source,expected", [
    ("raise RuntimeError()", b"VALID\n"), ("if :\n pass", b"INVALID 1\n"),
    ("print('हिंदी')", b"VALID\n"), ("  pass", b"INVALID 1\n")])
def test_compiler_only(source, expected):
    assert subprocess.check_output([sys.executable, "-I", "-B", "-S", "-c", sandbox.CHECK],
                                   input=source.encode()).replace(b"\r\n", b"\n") == expected


@pytest.mark.parametrize("output,removed,expected", [
    (b"VALID\n", 0, "VALID"), (b"INVALID 2\n", 0, "INVALID line 2"),
    (b"unexpected", 0, "UNAVAILABLE"), (b"VALID\n", 1, "CLEANUP_UNKNOWN"),
    (None, 0, "TIMEOUT")])
def test_adapter(local, output, removed, expected):
    source = "x = 'input-only'"
    call = Mock(side_effect=[Mock(returncode=0, stdout=output) if output else
                             subprocess.TimeoutExpired("docker", 12), Mock(returncode=removed)])
    assert sandbox._run(call, source, IMAGE).startswith(expected)
    run, cleanup = call.call_args_list
    args, data = run.args
    assert data == source.encode() and source not in str(args)
    assert {"--network=none", "--read-only", "--cap-drop=ALL", "--pull=never",
            "--user=65534:65534", "--cpus=0.5", "--memory=128m", "--pids-limit=16",
            "--security-opt=no-new-privileges", IMAGE} <= set(args)
    assert not any(a.startswith(("--mount", "--volume", "--privileged")) for a in args)
    assert cleanup.args[0] == ["rm", "--force", args[2]]


@pytest.mark.parametrize("answer,status", [
    (False, "APPROVAL_DECLINED"), ("yes", "APPROVAL_DECLINED"), (True, "SUCCESS")])
def test_approval(local, monkeypatch, answer, status):
    adapter = Mock(return_value="VALID")
    monkeypatch.setattr(guard, "check", adapter)
    out = guard.run_sandbox("private_text", local, confirm=lambda _: answer, emit=Mock())
    assert out.status == status
    assert adapter.call_count == int(answer is True)
    events = local.store.list_events(out.session_id)
    assert events[1].kind == "SANDBOX" and events[-1].kind == "END"
    assert "private_text" not in str(events)


def test_socket(local, monkeypatch):
    pytest.importorskip("httpx")
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from dashboard.server import create_app, ORIGIN
    monkeypatch.setattr(guard, "check", lambda *_: "VALID")
    with TestClient(create_app(local, "test"), base_url=ORIGIN) as c:
        with c.websocket_connect("ws://127.0.0.1:8765/turn", headers={"origin": ORIGIN}) as ws:
            ws.send_text("test")
            ws.send_json({"mode": "sandbox", "text": "pass"})
            assert ws.receive_json()["activity"] == "Review"
            ws.send_json({"approve": ws.receive_json()["ticket"]})
            assert ws.receive_json()["activity"] == "Check"
            assert ws.receive_json()["activity"] == "Cleanup"
            assert ws.receive_json()["status"] == "SUCCESS"


@pytest.mark.skipif(os.getenv("CODEGUARD_DOCKER_TEST") != "1", reason="opt-in Windows Docker Desktop")
def test_live_docker():
    assert sandbox.check("raise Exception()", authorize("raise Exception()")) == "VALID"
    assert sandbox.check("if :", authorize("if :")) == "INVALID line 1"
