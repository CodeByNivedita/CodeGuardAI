import pytest
from types import SimpleNamespace
from unittest.mock import Mock
pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient
from dashboard import server

HEADERS = {"origin": server.ORIGIN, "authorization": "Bearer demo"}
URL = "/api/inventory"


@pytest.fixture
def client(tmp_path):
    with TestClient(server.create_app(SimpleNamespace(root=tmp_path), "demo"),
                    base_url=server.ORIGIN) as instance:
        yield instance


@pytest.mark.parametrize("headers,query,body", [
    ({"origin": "https://invalid"}, "", ""), ({"authorization": "bad"}, "", ""),
    ({"host": "invalid"}, "", ""), ({}, "?path=elsewhere", ""), ({}, "", '{"path":"other"}')])
def test_boundary(client, monkeypatch, headers, query, body):
    spy = Mock()
    monkeypatch.setattr(server, "inspect_repository", spy)
    assert client.post(URL + query, headers={**HEADERS, **headers}, content=body).status_code in (400,403)
    client.get("/api/state", headers=HEADERS)
    spy.assert_not_called()


def test_rescan(client, tmp_path, monkeypatch):
    def run():
        return client.post(URL, headers=HEADERS)
    assert run().json()["status"] == "empty"
    with monkeypatch.context() as scope:
        scope.setattr(server, "inspect_repository", Mock(side_effect=RuntimeError("hidden")))
        failed = run()
        assert failed.status_code == 500 and "hidden" not in failed.text
    (tmp_path / "requirements.txt").write_text("fastapi")
    assert "FastAPI declared" in run().text


def test_single_scan(client, monkeypatch):
    from threading import Event, Thread
    start, finish = Event(), Event()
    def hold(*args):
        start.set()
        finish.wait(5)
    monkeypatch.setattr(server, "inspect_repository", hold)
    worker = Thread(target=client.post, args=(URL,), kwargs={"headers": HEADERS})
    worker.start()
    try:
        assert start.wait(3)
        assert client.post(URL, headers=HEADERS).status_code == 409
    finally:
        finish.set()
        worker.join()
