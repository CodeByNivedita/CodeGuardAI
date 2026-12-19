import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.pushguard_demo import fixture, run, MARK, URL, Offline
from codeguard.modules.pushguard import report, verdict


class ScanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.git = self.root / ".git"
        fixture(self.root)

    def test_safe_readonly(self):
        def snapshot():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        (self.root / "demo.py").write_bytes(MARK)
        before = snapshot()
        with patch("subprocess.Popen", side_effect=AssertionError):
            self.assertTrue(run(self.root)[0])
        self.assertEqual(before, snapshot())

    def test_staged_only(self):
        fixture(self.root, staged=MARK)
        ok, text = run(self.root)
        self.assertFalse(ok)
        self.assertIn("INDEX_GITLEAKS", text)
        self.assertNotIn("OUTGOING_GITLEAKS", text)
        self.assertNotIn(MARK.decode(), text)

    def test_deleted_at_tip(self):
        fixture(self.root, middle=MARK)
        text = run(self.root)[1]
        self.assertIn("OUTGOING_GITLEAKS", text)
        self.assertNotIn("INDEX_GITLEAKS", text)

    def test_destination(self):
        self.assertFalse(run(self.root, approved=URL.upper())[0])
        self.assertFalse(report(self.root, "../demo", approved=URL, scanner=Offline())[0])

    def test_path(self):
        fixture(self.root, name=".env.local")
        self.assertIn("INDEX_SENSITIVE_PATH", run(self.root)[1])
        fixture(self.root, name="../bad")
        self.assertFalse(run(self.root)[0])

    def test_absent(self):
        with patch.dict(os.environ, {"CODEGUARD_GITLEAKS": ""}):
            self.assertIn("SCANNER_UNAVAILABLE", run(self.root, scanner=None)[1])

    def test_incomplete(self):
        (self.git / "refs/remotes/origin/demo").unlink()
        self.assertFalse(run(self.root)[0])

    def test_config(self):
        with (self.git / "config").open("ab") as stream:
            stream.write(b"[include]\npath = invalid\n")
        self.assertFalse(run(self.root)[0])

    def test_hard_link(self):
        os.link(self.git / "index", self.root / "copy")
        self.assertFalse(run(self.root)[0])

    def test_checksum(self):
        with (self.git / "index").open("ab") as stream:
            stream.write(b"x")
        self.assertFalse(run(self.root)[0])

    def test_limits(self):
        for data in (b"x"*270000, b"\x00", b"\xff"):
            fixture(self.root, staged=data)
            self.assertFalse(run(self.root)[0])

    def test_failure(self):
        for error in (KeyboardInterrupt(), TimeoutError("PRIVATE"), ValueError("PRIVATE")):
            with patch.object(Offline, "__call__", side_effect=error):
                ok, text = run(self.root)
                self.assertFalse(ok)
                self.assertNotIn("PRIVATE", text)

    def test_parser(self):
        self.assertFalse(verdict(0, "[]"))
        self.assertTrue(verdict(42, ""))
        for code, value in ((1, "[]"), (0, ""), (0, "[1]"), (0, "null")):
            with self.assertRaises(ValueError):
                verdict(code, value)

    def test_drift(self):
        for path in ("index", "refs/heads/demo", "refs/remotes/origin/demo"):
            fixture(self.root)
            with patch.object(Offline, "check", side_effect=lambda: ((self.git/path).unlink(), Offline.identity)[1]):
                self.assertIn("INCOMPLETE", run(self.root, preview=True)[1])
