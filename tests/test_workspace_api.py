"""V2 workspace endpoints: shared repository state, memory control and runs.

The loopback boundary is part of the contract, so these check authorisation
and method handling alongside the payloads.
"""
import pytest
from unittest.mock import Mock

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient

from dashboard.server import ORIGIN, create_app
from test_orchestrator import configured, service  # noqa: F401

AUTH = {"Authorization": "Bearer test"}


@pytest.fixture
def client(configured):
    with TestClient(create_app(configured, "test"), base_url=ORIGIN) as c:
        yield c


# ------------------------------------------------------------- boundary

@pytest.mark.parametrize("path", ["/api/v2/readiness", "/api/v2/repositories",
                                  "/api/v2/memory", "/api/v2/runs"])
def test_reads_require_the_private_token(client, path):
    assert client.get(path).status_code == 403
    assert client.get(path, headers=AUTH).status_code == 200


@pytest.mark.parametrize("path", ["/api/v2/readiness", "/api/v2/memory"])
def test_reads_reject_a_foreign_origin(client, path):
    assert client.get(path, headers={**AUTH, "origin": "http://evil"}
                      ).status_code == 403


def test_reads_reject_a_foreign_host(client):
    assert client.get("/api/v2/readiness", headers={**AUTH, "host": "evil"}
                      ).status_code == 403


def test_actions_require_the_matching_origin(client):
    denied = client.post("/api/v2/memory/forget?scope=code",
                         headers={**AUTH, "origin": "http://evil"})
    assert denied.status_code == 403


def test_unlisted_methods_are_refused(client):
    assert client.delete("/api/v2/memory", headers={**AUTH, "origin": ORIGIN}
                         ).status_code == 403


# ------------------------------------------------------------ readiness

def test_readiness_describes_the_shared_header(client):
    body = client.get("/api/v2/readiness", headers=AUTH).json()
    assert body["active"] is None and body["sessions"] == 0
    assert "runtime" in body and isinstance(body["runtime"], str)
    assert body["memory"] is True


def test_readiness_publishes_the_stop_table(client):
    body = client.get("/api/v2/readiness", headers=AUTH).json()
    assert "TESTS_FAILED" in body["stops"]
    stop = body["stops"]["TESTS_FAILED"]
    assert stop["reason"] and stop["remediation"] and stop["state"] == "FAILED"


def test_readiness_publishes_lifecycle_labels(client):
    body = client.get("/api/v2/readiness", headers=AUTH).json()
    assert body["lifecycle"]["labels"]["VERIFIED"] == "Verified candidate"
    assert "ANALYSING" in body["lifecycle"]["states"]


def test_readiness_states_when_no_runtime_is_approved(client):
    body = client.get("/api/v2/readiness", headers=AUTH).json()
    assert "static analysis" in body["runtime"] or "approved" in body["runtime"]


# --------------------------------------------------------- repositories

def test_repositories_starts_empty(client):
    assert client.get("/api/v2/repositories", headers=AUTH).json()["sessions"] == []


def test_forgetting_an_unknown_session_is_not_an_error(client):
    body = client.post("/api/v2/repositories/forget?handle=" + "k" * 22,
                       headers={**AUTH, "origin": ORIGIN}).json()
    assert body["forgotten"] is False


def test_forget_rejects_a_malformed_handle(client):
    assert client.post("/api/v2/repositories/forget?handle=short",
                       headers={**AUTH, "origin": ORIGIN}).status_code == 400


def test_reindex_rejects_an_unknown_session(client):
    response = client.post("/api/v2/reindex?handle=" + "k" * 22,
                           headers={**AUTH, "origin": ORIGIN})
    assert response.status_code == 409
    assert "Reconnect" in response.json()["error"]


# ---------------------------------------------------------------- memory

def test_memory_reports_what_is_retained(client):
    body = client.get("/api/v2/memory", headers=AUTH).json()
    assert "no file contents" in body["detail"]["retained"]
    assert body["detail"]["settings"]["remember_code"] in (0, 1)


def test_memory_lists_its_control_surfaces(client):
    body = client.get("/api/v2/memory", headers=AUTH).json()
    for field in ("decisions", "experiences", "runs", "resumable", "commits"):
        assert field in body


def test_memory_settings_round_trip(client):
    saved = client.post("/api/v2/memory/settings?retention=30&remember_code=0",
                        headers={**AUTH, "origin": ORIGIN}).json()
    assert saved["retention_days"] == 30 and saved["remember_code"] == 0
    restored = client.post("/api/v2/memory/settings?remember_code=1",
                           headers={**AUTH, "origin": ORIGIN}).json()
    assert restored["remember_code"] == 1 and restored["retention_days"] == 30


def test_memory_settings_reject_an_impossible_retention(client):
    assert client.post("/api/v2/memory/settings?retention=99999",
                       headers={**AUTH, "origin": ORIGIN}).status_code == 400


def test_forget_rejects_an_unknown_scope(client):
    assert client.post("/api/v2/memory/forget?scope=everything",
                       headers={**AUTH, "origin": ORIGIN}).status_code == 400


@pytest.mark.parametrize("scope", ["all", "code", "experiences", "decisions",
                                   "runs"])
def test_every_documented_scope_is_accepted(client, scope):
    response = client.post("/api/v2/memory/forget?scope=" + scope,
                           headers={**AUTH, "origin": ORIGIN})
    assert response.status_code == 200
    assert response.json()["scope"] == scope


# ------------------------------------------------------------------ runs

def test_runs_lists_nothing_before_any_task(client):
    assert client.get("/api/v2/runs", headers=AUTH).json()["runs"] == []


def test_unknown_run_is_not_found(client):
    assert client.get("/api/v2/runs?run=" + "0" * 32,
                      headers=AUTH).status_code == 404


def test_malformed_run_id_is_refused(client):
    assert client.get("/api/v2/runs?run=nope", headers=AUTH).status_code == 400
