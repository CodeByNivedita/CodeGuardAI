import os
import unittest
from unittest.mock import patch, Mock

from codeguard.verification import compatibility as diag


class CompatibilityTests(unittest.TestCase):
    def test_version(self):
        self.assertTrue(diag.version_matches("8.24.1\r\n", "8.24.1"))
        for text in ("8.24.2", "8.24.1 extra", "v8.24.1", "8.24.1\nprivate"):
            self.assertFalse(diag.version_matches(text, "8.24.1"))
        self.assertFalse(diag.version_matches("9.0.0", "9.0.0"))

    def test_missing(self):
        with patch.dict(os.environ, {"CODEGUARD_GITLEAKS_VERSION": ""}):
            self.assertEqual(diag.diagnose(), "SCANNER_PENDING")

    def simulate(self, responses, identity="original", error=None):
        scanner = Mock(identity="original", side_effect=responses)
        scanner.check.return_value = identity
        with patch.object(diag, "os") as env, patch.object(diag, "Gitleaks",
                return_value=scanner, side_effect=error), patch.object(diag, "_version"), patch(
                "builtins.print") as output:
            env.name = "nt"
            status = diag.diagnose()
            output.assert_not_called()
            return status

    def test_controls(self):
        self.assertEqual(self.simulate([False, True]), "SCANNER_OBSERVED_PASS")
        for responses in ([True], [False, False], [ValueError("private")]):
            self.assertEqual(self.simulate(responses), "SCANNER_PROBE_INCONCLUSIVE")

    def test_changed(self):
        self.assertEqual(self.simulate([False, True], "changed"), "SCANNER_PROBE_INCONCLUSIVE")
        self.assertEqual(self.simulate([], error=ValueError("rules")), "SCANNER_IDENTITY_RULES_INCONCLUSIVE")

    def test_timeout_cancel(self):
        self.assertEqual(self.simulate([TimeoutError()]), "SCANNER_TIMEOUT")
        self.assertEqual(self.simulate([KeyboardInterrupt()]), "CANCELLED")

    @unittest.skipUnless(os.name == "nt" and os.getenv("CODEGUARD_VERIFY_SCANNER") == "1",
                         "real Windows scanner opt-in pending")
    def test_real_pinned_scanner(self):
        self.assertEqual(diag.diagnose(), "SCANNER_OBSERVED_PASS")
