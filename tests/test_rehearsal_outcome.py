import os
import unittest
from dataclasses import replace
from unittest.mock import patch

from scripts.rehearsal_demo import sandbox, r


class Outcome(unittest.TestCase):
    def setUp(self):
        ctx = sandbox()
        self.args, _, self.ref = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.agent, self.target, self.sid, _ = self.args
        self.store = self.agent.store

    def prepare(self, scenario="accept"):
        with patch.object(r, "_consume_once", return_value=lambda: "held") as capture:
            self.assertEqual(r._review(*self.args, "English", scenario, lambda _: True), "held")
        self.params = capture.call_args.args
        self.path, self.data = self.params[-2:]
        self.claim = self.path.with_suffix(".spent")
        self.result = self.path.with_name(self.path.stem + "-result.json")
        self.query = (self.store, self.target, self.sid, self.data["attempt"], scenario)

    def consume(self):
        return r._consume_once(*self.params)()

    def check(self, expected):
        self.assertEqual(r.outcome(*self.query), expected)

    def test_history_only(self):
        for scenario, code in r.RESULTS.items():
            self.prepare(scenario)
            self.check("UNCLAIMED")
            self.assertEqual(self.consume(), code)
            expected = "SIMULATED_TIMEOUT" if scenario == "timeout" else code
            def snapshot():
                return {p: p.read_bytes() for p in self.store.directory.glob("rehearse-*")}
            before = snapshot()
            with patch("socket.socket", side_effect=AssertionError), patch(
                    "subprocess.Popen", side_effect=AssertionError), patch.object(
                    r, "preflight", side_effect=AssertionError):
                self.check(expected)
                for language in r.TEXT:
                    message = r.describe(expected, language)
                    for secret in (self.sid, self.data["nonce"], str(self.path)):
                        self.assertNotIn(secret, message)
            self.assertEqual(before, snapshot())
            self.assertEqual(self.consume(), "BLOCKED")

    def test_interrupted_result(self):
        self.prepare()
        with patch.object(r, "private_record", side_effect=OSError):
            self.assertEqual(self.consume(), "UNKNOWN")
        self.ref.write_bytes((self.agent.root / ".git/refs/heads/demo").read_bytes())
        self.check("UNKNOWN")
        self.assertEqual(self.consume(), "BLOCKED")

    def test_mismatch(self):
        self.prepare()
        self.consume()
        for index, value in [(1, replace(self.target, identity="0"*64)), (2, "0"*32),
                             (3, "../bad"), (3, "a"*10000), (4, "reject")]:
            args = list(self.query)
            args[index] = value
            self.assertEqual(r.outcome(*args), "INVALID")

    def test_conflicting_result(self):
        self.prepare()
        self.consume()
        self.result.write_bytes(r.sp.seal(self.result, dict(approval=self.data, status="UNKNOWN")))
        self.check("INVALID")
        self.claim.unlink()
        self.check("INVALID")

    def test_invalid_approval(self):
        self.prepare()
        for extra in (dict(extra=1), dict(pid=True), dict(plan=dict(self.data["plan"], checks=True))):
            self.path.write_bytes(r.sp.seal(self.path, dict(self.data, **extra)))
            self.check("INVALID")

    def test_torn_and_tampered(self):
        self.prepare()
        self.consume()
        for p in (self.result, self.claim, self.path, self.result.with_suffix(".key")):
            raw = p.read_bytes()
            p.write_bytes(raw[:-1])
            self.check("INVALID")
            p.write_bytes(raw)

    def test_link(self):
        self.prepare()
        os.link(self.path, self.claim)
        self.check("INVALID")

    def test_cross_attempt(self):
        self.prepare()
        self.consume()
        old = self.data
        self.prepare()
        self.consume()
        self.claim.write_bytes(r.sp.seal(self.path, dict(state="CLAIMED", approval=old)))
        self.check("INVALID")
