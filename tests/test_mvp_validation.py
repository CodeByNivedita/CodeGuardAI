import json
import socket
import unittest
from unittest.mock import patch

from scripts import mvp_validation as v


class ValidationTests(unittest.TestCase):
    def test_real_local_run(self):
        report = v.validate()
        self.assertEqual(report["result"], "OFFLINE_PASS")
        self.assertEqual(list(report["checks"].values()), ["PASS"] * 3)
        self.assertEqual(report["benchmark"]["overall"]["passed"], 20)
        self.assertEqual(report["publication"], "BLOCKED")
        self.assertEqual(report["approvals"], "SIMULATED")
        for key in ("live_provider", "pinned_gitleaks", "integrated_docker"):
            self.assertEqual(report[key], "PENDING")

    def test_refusal_failure_stops(self):
        with patch.object(v, "refusal", return_value=1), patch.object(v, "workflow") as work:
            result = v.validate()
        self.assertEqual(result["checks"], dict(refusal="FAIL", workflow="SKIPPED", benchmarks="SKIPPED"))
        work.assert_not_called()

    def test_error_is_private(self):
        with patch.object(v, "refusal", return_value=True), patch.object(
                v, "demo", side_effect=RuntimeError("private marker")):
            result = v.validate()
        self.assertEqual(result["checks"]["workflow"], "ERROR")
        self.assertNotIn("private marker", json.dumps(result))

    def test_caught_transport_is_still_blocked(self):
        original = socket.socket

        def attempt():
            try:
                socket.socket()
            except PermissionError:
                return True
            return False

        with patch.object(v, "refusal", attempt):
            result = v.validate()
        self.assertEqual(result["checks"]["refusal"], "BLOCKED")
        self.assertEqual(result["transport"], "ATTEMPT_BLOCKED")
        self.assertIs(socket.socket, original)

    def test_bad_exit(self):
        with patch.object(v, "demo", return_value=False):
            self.assertFalse(v.workflow())

    def test_one_failure_in_suite(self):
        with patch.object(v, "refusal", return_value=True), patch.object(v, "workflow", return_value=True), \
                patch.object(v, "measure", side_effect=lambda case: (
                    case[1], "ERROR" if case == v.CASES[0] else "PASS", 10)):
            report = v.validate()
        self.assertEqual(report["result"], "INCOMPLETE")
        self.assertEqual(report["benchmark"]["overall"]["passed"], 19)

    def test_partial_suite(self):
        with patch.object(v, "CASES", v.CASES[:-1]):
            with self.assertRaises(ValueError):
                v.suite()
