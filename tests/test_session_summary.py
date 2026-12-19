import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.agent_demo import (agent, demo, fixture, SOURCE, testguard, observation,
                                offline, fake_response, summary, evidence)


class SummaryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "project"
        self.controller = fixture(self.root)
        env = patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE="sha256:"+"a"*64)
        env.start()
        self.addCleanup(env.stop)

    def repair(self, apply=False, rollback=False):
        steps = [observation("ASSERT", True), observation("EXPECTED"), observation("PASS"),
                 dict(status="INCONCLUSIVE") if rollback else observation("PASS")]
        request = "do apply the verified fix for addition" if apply else "do fix addition"
        with patch.object(testguard, "execute", side_effect=steps):
            out = agent.run(self.controller, request, cloud=True, apply=apply, confirm=lambda _: True,
                            guard_factory=lambda: offline(lambda *_: fake_response(SOURCE.replace("-", "+"))))[1]
        self.assertEqual(out.status, "FAILED" if rollback else "SUCCESS")
        return out.session_id

    def test_privacy_and_read_only(self):
        sid = self.repair()
        store = self.controller.store
        before = store.list_events(sid)
        with patch.object(testguard, "execute") as worker, patch("socket.socket") as network:
            report = summary(self.controller, sid)
            self.assertEqual(report["kind"], "PROPOSAL")
            self.assertEqual(report["post_check"], "NOT_RUN")
            self.assertFalse(report["fresh_tests"])
            worker.assert_not_called()
            network.assert_not_called()
        self.assertEqual(before, store.list_events(sid))
        for secret in (sid, str(self.root), "calc.py", "sha256:", "return a"):
            self.assertNotIn(secret, json.dumps(report))

    def test_conflict(self):
        sid = self.repair(True)
        self.assertEqual(summary(self.controller, sid)["kind"], "APPLIED")
        (self.root / "calc.py").write_bytes(SOURCE.encode())
        report = summary(self.controller, sid)
        self.assertEqual(report["proof"], "CONFLICT")
        self.assertEqual(report["kind"], "UNVERIFIED")

    def test_rollback(self):
        report = summary(self.controller, self.repair(True, True))
        self.assertEqual((report["session"], report["kind"]), ("FAILED", "RESTORED"))
        self.assertEqual(report["post_check"], "NOT_VERIFIED")

    def test_tamper(self):
        sid = self.repair()
        path = evidence.receipt(self.controller.store, sid)
        path.write_bytes(path.read_bytes() + b" ")
        self.assertEqual(summary(self.controller, sid)["proof"], "INCONCLUSIVE")

    def test_no_lookup_on_bad_id(self):
        with patch.object(evidence, "verify") as verify:
            for value in ("../private", None, "0"*33):
                self.assertEqual(summary(self.controller, value)["session"], "UNAVAILABLE")
            verify.assert_not_called()

    def test_demo(self):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(demo(False), 0)
        self.assertIn("rejected simulated evidence", output.getvalue())
