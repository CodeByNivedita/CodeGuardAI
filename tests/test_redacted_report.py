from contextlib import redirect_stdout
import io
import os
import tempfile
import unittest
from unittest.mock import patch

from scripts import readiness_demo as demo
from scripts import validate_candidate as v


class SummaryTests(unittest.TestCase):
    def capture(self, fn):
        out = io.StringIO()
        with redirect_stdout(out):
            status = fn()
        text = out.getvalue()
        self.assertLess(len(text), 1024)
        self.assertIn("PUBLICATION BLOCKED", text)
        for value in ("private", "sha256:", "a"*64, "OBSERVED_"):
            self.assertNotIn(value, text)
        return status, text

    def test_offline(self):
        _, text = self.capture(demo.main)
        self.assertIn("test receipt rejected", text)
        self.assertIn("simulated_rehearsal SIMULATED_ACCEPTED", text)
        self.assertIn("bare_target_with_history SIMULATED", text)

    def test_pending(self):
        with patch.object(v, "diagnose", return_value="SCANNER_PENDING"), patch.object(v, "fixture") as f:
            status, text = self.capture(v.main)
            f.assert_not_called()
        self.assertEqual(status, "SCANNER_PENDING")
        self.assertIn("candidate_execution SKIPPED", text)

    def test_cancel(self):
        with patch.object(v, "diagnose", side_effect=KeyboardInterrupt):
            self.assertEqual(self.capture(v.main)[0], "CANCELLED")

    def exercise(self, approve=True, images=(True, True), stale=False, cleanup=False, uncertain=False):
        result = v.c.testguard.decode(b'[0,"MATCH",["PASS"],"8.4","3.13"]', 1)
        if uncertain:
            result["cleanup_unknown"] = "private"

        class Folder(tempfile.TemporaryDirectory):
            def __exit__(self, *args):
                super().__exit__(*args)
                if cleanup:
                    raise OSError("private")

        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
            "CODEGUARD_TESTGUARD_IMAGE": "sha256:" + "a"*64,
            "CODEGUARD_TESTGUARD_DESCRIPTOR": "sha256:" + "b"*64,
        }), patch.object(tempfile, "tempdir", folder), patch.object(
            tempfile, "TemporaryDirectory", Folder
        ), patch.object(v.c, "FORMAT", "SIMULATION"), patch.object(
            v, "temp_root", return_value=folder
        ), patch.object(v, "diagnose", return_value="SCANNER_OBSERVED_PASS"), patch.object(
            v.c, "scan", return_value="a"*64
        ), patch.object(v.c.testguard, "execute", return_value=result), patch.object(
            v, "matches", side_effect=images
        ), patch.object(v, "consent", return_value=approve), patch.object(
            v.d, "preflight", wraps=v.d.preflight, side_effect=ValueError("private") if stale else None
        ), patch.object(v.r, "interactive", return_value=False):
            return self.capture(v.main)

    def test_decline(self):
        status, text = self.exercise(False)
        self.assertEqual(status, "DECLINED")
        self.assertIn("image_check SKIPPED", text)
        self.assertIn("simulated_rehearsal DECLINED", self.exercise()[1])

    def test_unavailable(self):
        self.assertIn("candidate_execution SKIPPED", self.exercise(images=[False])[1])

    def test_drift(self):
        status, text = self.exercise(images=[True, False])
        self.assertEqual(status, "IMAGE_RECHECK_INCONCLUSIVE")
        self.assertIn("bare_target_with_history SKIPPED", text)

    def test_stale(self):
        status, text = self.exercise(stale=True)
        self.assertEqual(status, "FIXTURE_OR_PREFLIGHT_INCONCLUSIVE")
        self.assertIn("simulated_rehearsal SKIPPED", text)

    def test_uncertain(self):
        self.assertIn("container_cleanup UNKNOWN", self.exercise(uncertain=True)[1])
        status, text = self.exercise(cleanup=True)
        self.assertEqual(status, "CLEANUP_INCONCLUSIVE")
        self.assertIn("fixture_cleanup UNKNOWN", text)

    def test_untrusted_status(self):
        with patch.object(v, "diagnose", return_value="private"):
            self.assertEqual(self.capture(v.main)[0], "PREREQUISITES_INCONCLUSIVE")

    def test_real_entry_stops_before_fixture(self):
        with patch.object(v, "fixture") as build, patch.dict(os.environ, {
            "CODEGUARD_TESTGUARD_DESCRIPTOR": ""
        }), patch.object(v, "diagnose", return_value="SCANNER_OBSERVED_PASS"), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(v.main(), "IMAGE_EVIDENCE_PENDING")
            build.assert_not_called()
        self.assertIn("scanner_controls OBSERVED_PASS", out.getvalue())
        self.assertIn("image_check PENDING", out.getvalue())
        self.assertIn("receipt_auth SKIPPED", out.getvalue())
