import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.pushguard_demo import fixture, run, URL


class PreviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        fixture(self.root, name="private.md")

    def test_local(self):
        for language in ("English", "Hindi", "Hinglish"):
            ok, text = run(self.root, preview=True, language=language)
            self.assertFalse(ok)
            for expected in ("README", "Python", "Markdown", "PROOF_MISSING", "INDEX changed=2"):
                self.assertIn(expected, text)
            self.assertNotIn("private.md", text)
            self.assertNotIn(URL, text)

    def test_repair_cannot_release(self):
        for state in ("PROOF_STALE_OR_INVALID", "PROOF_NOT_APPLIED", "APPLIED_PYTHON_SCOPE_ONLY"):
            with patch("codeguard.modules.pushguard.proof", return_value=state):
                ok, text = run(self.root, preview=True)
                self.assertFalse(ok)
                self.assertIn(state, text)
                self.assertIn("GIT_HISTORY_PROOF_INSUFFICIENT", text)

    def test_receipt_kinds(self):
        from codeguard.modules.pushguard import classify
        for kind in ("PROPOSAL", "RESTORED"):
            self.assertEqual(classify(dict(kind=kind, post_check="PASSED")), "PROOF_NOT_APPLIED")
        self.assertEqual(classify(dict(kind="APPLIED", post_check="PASSED")), "APPLIED_PYTHON_SCOPE_ONLY")

    def test_invalid_receipt(self):
        self.assertIn("PROOF_INVALID", run(self.root, preview=True, sid="../private")[1])

    def test_binding(self):
        def binding():
            return run(self.root, preview=True)[1].split("binding=")[1].split()[0]
        first = binding()
        fixture(self.root, staged=b"different", name="private.md")
        self.assertNotEqual(first, binding())

    def test_cli_rejects_publication(self):
        try:
            from typer.testing import CliRunner
        except ImportError:
            self.skipTest("Typer unavailable")
        from codeguard.cli import app
        with patch("codeguard.modules.pushguard.report") as call:
            result = CliRunner().invoke(app, ["push", "--branch", "demo"])
            self.assertEqual(result.exit_code, 3)
            call.assert_not_called()
