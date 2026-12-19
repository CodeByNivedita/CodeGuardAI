import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from codeguard.execution.capture import BoundedCapture
from codeguard.modules.pushguard import completed, probe
from scripts.pushguard_demo import fixture, run, Offline


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.proc = SimpleNamespace(stdout=BoundedCapture(), stderr=BoundedCapture())

    def check(self, code=0, sent=(5,), alive=False):
        return completed(self.proc, code, list(sent), 5, alive)

    def test_probe(self):
        self.assertRaises(ValueError, probe, lambda *_: False, 1)
        self.assertRaises(ValueError, probe, lambda *_: True, 1)
        probe(lambda data, _: b"gitleaks:allow" in data, 1)

    def test_clean(self):
        self.proc.stdout.append(b"[]\n")
        self.assertFalse(self.check())

    def test_sensitive(self):
        self.proc.stdout.append(b'[{"RuleID":"demo"}]')
        self.assertTrue(self.check(42))
        self.assertRaises(ValueError, self.check)

    def test_partial_or_timeout(self):
        self.proc.stdout.append(b"[]")
        for args in [(None,), (False,), (1,), (0, (4,)), (0, ()), (0, (5,), True)]:
            self.assertRaises(ValueError, self.check, *args)

    def test_bad_report(self):
        for raw in [b"", b"null", b"{}", b"[1]", b"\x1b[31m[]", b"x"*200000]:
            self.proc.stdout = BoundedCapture()
            self.proc.stdout.append(raw)
            for code in [0, 42]:
                self.assertRaises(ValueError, self.check, code)

    def test_warning_or_failure(self):
        self.proc.stdout.append(b"[]")
        self.proc.stderr.append(b"private")
        self.assertRaises(ValueError, self.check)
        self.proc.stderr.mark_failed()
        self.assertRaises(ValueError, self.check)

    def test_metadata_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            fixture(root)
            (root / ".git/refs/heads/demo.lock").touch()
            self.assertFalse(run(root)[0])

    def test_changed_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            fixture(root)
            with patch.object(Offline, "check", return_value=("changed",)):
                self.assertFalse(run(root)[0])
