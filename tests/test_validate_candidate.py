import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch, Mock

from scripts import validate_candidate as v
from scripts.validation_demo import demo


class IntegratedTests(unittest.TestCase):
    def setUp(self):
        self.pair = tuple("sha256:" + ch*64 for ch in "ab")
        env = patch.dict(os.environ, CODEGUARD_PUSH_ORIGIN=v.d.ORIGIN,
                         CODEGUARD_TESTGUARD_IMAGE=self.pair[0],
                         CODEGUARD_TESTGUARD_DESCRIPTOR=self.pair[1])
        env.start()
        self.addCleanup(env.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()

    def test_evidence(self):
        for pair in (self.pair, self.pair[::-1], self.pair[:1], self.pair + ("extra",)):
            call = Mock(return_value=SimpleNamespace(returncode=0, stdout=" ".join(pair).encode()))
            with patch.object(v, "docker_call", lambda fn: fn(call)):
                self.assertEqual(v.matches(self.pair), pair == self.pair)
                self.assertEqual(call.call_args.args[0][:2], ["image", "inspect"])
        with patch.object(v, "docker_call", return_value="UNAVAILABLE"):
            self.assertFalse(v.matches(self.pair))
        os.environ["CODEGUARD_TESTGUARD_DESCRIPTOR"] = ""
        self.assertRaises(ValueError, v.evidence)

    def test_receipt(self):
        self.assertIn("test receipt rejected", demo())

    def invoke(self, consent, images):
        result = v.c.testguard.decode(b'[0,"MATCH",["PASS"],"8.4","3.13"]', 1)
        with patch.object(v.c, "FORMAT", "SIMULATION"), patch.object(v.c, "scan", return_value="b"*64), \
             patch.object(v, "consent", return_value=consent), patch.object(v, "matches", side_effect=images), \
             patch.object(v.c.testguard, "execute", return_value=result) as execute, \
             patch.object(v.r, "interactive", return_value=True) as review:
            return v.validate(self.folder, self.pair), execute.call_count, review.call_count

    def test_refuse(self):
        self.assertEqual(self.invoke(False, []), ("DECLINED", 0, 0))

    def test_mismatch(self):
        self.assertEqual(self.invoke(True, [False]), ("IMAGE_CHECK_INCONCLUSIVE", 0, 0))

    def test_drift(self):
        self.assertEqual(self.invoke(True, [True, False]), ("IMAGE_RECHECK_INCONCLUSIVE", 1, 0))

    def test_two_gates(self):
        self.assertEqual(self.invoke(True, [True, True]), ("SIMULATED_ACCEPTED", 1, 1))

    def test_no_scanner(self):
        with patch.object(v, "diagnose", return_value="SCANNER_PENDING"), patch.object(v, "fixture") as make:
            self.assertEqual(v.main(), "SCANNER_PENDING")
            make.assert_not_called()

    def test_advanced(self):
        agent, target = v.fixture(self.folder)
        ref = target.bare / "refs/heads/demo"
        ref.write_bytes((agent.root / ".git/refs/heads/demo").read_bytes())
        self.assertNotEqual(target.observe(agent.root)[0], v.c.snapshot(agent.root, "demo", v.SCOPE)[0][-3])
