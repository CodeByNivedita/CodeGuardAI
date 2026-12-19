"""Loopback review contract with a real disposable receipt and mocked worker."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, SkipTest
from unittest.mock import patch
import os

try:
    from fastapi.testclient import TestClient
    from dashboard.server import create_app, ORIGIN
except (ImportError, RuntimeError) as exc:
    if "fastapi" in str(exc) or "httpx" in str(exc):
        raise SkipTest("Dashboard dependencies missing") from None
    raise

from scripts.agent_demo import fixture, agent, observation, testguard, offline, SOURCE, fake_response

URL = "/api/agent-proof"


class DashboardAgent(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "project"
        self.controller = fixture(self.root)
        env = patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE="sha256:"+"a"*64)
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(create_app(self.controller, "test"), base_url=ORIGIN)
        self.addCleanup(self.client.close)
        self.headers = {"Authorization": "Bearer test", "Origin": ORIGIN, "X-CodeGuard-Session": "1"*32}

    def test_boundary(self):
        with patch("dashboard.server.proof_summary") as lookup:
            for key in self.headers:
                headers = self.headers.copy()
                del headers[key]
                self.assertEqual(self.client.post(URL, headers=headers).status_code,
                                 400 if key == "X-CodeGuard-Session" else 403)
            for key in ("Origin", "Host", "Authorization"):
                self.assertEqual(self.client.post(URL, headers={**self.headers, key: "other"}).status_code, 403)
            self.assertEqual(self.client.post(URL, headers=self.headers, content="x").status_code, 400)
            self.assertEqual(self.client.post(URL+"?sid=x", headers=self.headers).status_code, 400)
            self.assertEqual(self.client.post(URL, headers={**self.headers,
                             "X-CodeGuard-Session": "../x"}).status_code, 400)
            lookup.assert_not_called()

    def test_unavailable(self):
        response = self.client.post(URL, headers=self.headers)
        self.assertEqual(response.json()["proof"], "INCONCLUSIVE")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertNotIn("1"*32, response.text)

    def test_drift(self):
        with patch("dashboard.server.identity", return_value=(-1, -1)):
            self.assertEqual(self.client.post(URL, headers=self.headers).status_code, 403)

    def test_error_redaction_and_unlock(self):
        with patch("dashboard.server.proof_summary", side_effect=ValueError("private marker")):
            response = self.client.post(URL, headers=self.headers)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("private marker", response.text)
        self.assertEqual(self.client.post(URL, headers=self.headers).status_code, 200)

    def test_receipt_and_timeline(self):
        with patch.object(testguard, "execute", side_effect=[
                observation("ASSERT", True), observation("EXPECTED"), observation("PASS")]):
            outcome = agent.run(self.controller, "do fix addition", cloud=True, confirm=lambda _: True,
                                guard_factory=lambda: offline(lambda *_: fake_response(SOURCE.replace("-", "+"))))[1]
        self.assertEqual(outcome.status, "SUCCESS")
        self.headers["X-CodeGuard-Session"] = outcome.session_id
        rows = self.client.get("/api/state", headers=self.headers).json()["rows"]
        self.assertIn("RECOVERY_VERIFIED", [e["kind"] for e in rows[0]["events"]])
        with patch.object(testguard, "execute") as worker:
            response = self.client.post(URL, headers=self.headers)
            data = response.json()
            self.assertEqual((data["kind"], data["proof"]), ("PROPOSAL", "MATCH"))
            self.assertFalse(data["fresh_tests"])
            for private in (outcome.session_id, "calc.py", str(self.root), "sha256:"):
                self.assertNotIn(private, response.text)
            (self.root / "calc.py").write_bytes(SOURCE.replace("-", "+").encode())
            self.assertEqual(self.client.post(URL, headers=self.headers).json()["proof"], "CONFLICT")
            worker.assert_not_called()
