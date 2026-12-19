import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codeguard.modules.pushguard import _guidance
from scripts.pushguard_demo import fixture, run, Offline, MARK, URL


class CommitGuidance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        fixture(self.root)

    def preview(self, **opts):
        ok, text = run(self.root, preview=True, **opts)
        self.assertFalse(ok)
        return text

    def test_empty_index(self):
        text = self.preview()
        self.assertNotIn("Suggested subject", text)
        self.assertIn("OUTGOING | Modify Python (1)", text)
        self.assertNotIn("README", run(self.root)[1])

    def test_split_and_private(self):
        fixture(self.root, staged=b"IGNORE PRIVATE", name="hidden.md")
        def files():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        old = files()
        for lang, label in zip(("English", "Hindi", "Hinglish"),
                               ("Suggested subject", "सुझाया गया शीर्षक", "Commit sujhav")):
            text = self.preview(language=lang)
            self.assertIn("INDEX | " + label, text)
            self.assertIn("GIT_HISTORY_PROOF_INSUFFICIENT", text)
            for private in ("PRIVATE", "hidden", URL, "demo@example"):
                self.assertNotIn(private, text)
        self.assertIn("Add Markdown (1) / Remove Python (1)", self.preview())
        self.assertEqual(old, files())

    def test_reversion_and_middle_finding(self):
        fixture(self.root, base=b"v2", middle=b"intermediate")
        text = self.preview()
        self.assertIn("OUTGOING changed=1", text)
        self.assertIn("OUTGOING | No net changes", text)
        self.assertNotIn("README", text)
        fixture(self.root, base=b"v2", middle=MARK, staged=b"new")
        text = self.preview()
        self.assertIn("OUTGOING_GITLEAKS", text)
        self.assertNotIn("README", text)
        self.assertNotIn("Suggested", text)

    def test_failure_closed(self):
        fixture(self.root, staged=b"private")
        for error in (KeyboardInterrupt(), TimeoutError("private"), ValueError("private")):
            with patch.object(Offline, "__call__", side_effect=error):
                self.assertIn(self.preview(), ("BLOCKED CANCELLED", "BLOCKED INCOMPLETE | Check destination, history, index, scanner and limits."))
        with patch("codeguard.modules.pushguard.Gitleaks", side_effect=OSError):
            text = self.preview(scanner=None)
            self.assertIn("SCANNER_UNAVAILABLE", text)
            self.assertNotIn("Suggested", text)
            self.assertNotIn("README", text)

    def test_stale(self):
        fixture(self.root, staged=b"private")
        def drift():
            fixture(self.root, staged=b"new")
            return Offline.identity
        with patch.object(Offline, "check", side_effect=drift):
            self.assertTrue(self.preview().startswith("BLOCKED INCOMPLETE"))

    def test_bounded(self):
        paths = ("cli.py", "a.py", "test_x.py", "README", "package.json", "a.md", "x")
        rows = _guidance("INDEX", {"old": 1}, dict.fromkeys(paths, 2), "English")
        self.assertLessEqual(len(rows[0].split(" | ")[2]), 72)
        self.assertIn("Remove other", rows[1])
