import tempfile
import unittest
from pathlib import Path

from codeguard.modules.pushguard import _guidance
from scripts.pushguard_demo import fixture, run, MARK


class ReadmeGuidance(unittest.TestCase):
    def test_mixed(self):
        text = "\n".join(_guidance("INDEX", {"tests/private.py": 1, "cli.py": 1},
                                   {"cli.py": 2, "requirements-dev.txt": 1}, "English"))
        for phrase in ("CLI examples", "installation steps", "test instructions", "Remove tests"):
            self.assertIn(phrase, text)
        self.assertNotIn("private", text)

    def test_readme_states(self):
        for a, b, expected in ((1, 2, "modified"), (1, None, "removed"), (None, 1, "added")):
            rows = _guidance("INDEX", {"readme.md": a} if a else {},
                             {"readme.md": b} if b else {}, "English")
            self.assertIn("INDEX | README " + expected, rows[-1])

    def test_unknown(self):
        self.assertNotIn("README", str(_guidance("INDEX", {}, {"unknown": 1}, "English")))

    def test_scopes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            fixture(root, name="cli.py")
            for language, phrase in (("English", "Check CLI"), ("Hindi", "CLI के"), ("Hinglish", "CLI examples aur")):
                ok, text = run(root, preview=True, language=language)
                self.assertFalse(ok)
                self.assertIn("INDEX | README | " + phrase, text)
                self.assertNotIn("OUTGOING | README | " + phrase, text)
                self.assertIn("OUTGOING | README | ", text)

    def test_suppress_both(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for opts in (dict(name=".env.local"), dict(staged=MARK), dict(middle=MARK)):
                fixture(root, **opts)
                ok, text = run(root, preview=True)
                self.assertFalse(ok)
                self.assertIn("BLOCKED", text)
                for word in ("README", "Suggested", ".env", "SYNTHETIC"):
                    self.assertNotIn(word, text)
