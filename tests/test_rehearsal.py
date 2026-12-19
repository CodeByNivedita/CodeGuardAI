import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from types import SimpleNamespace

from scripts.rehearsal_demo import sandbox, r, d


class RehearsalTests(unittest.TestCase):
    def setUp(self):
        ctx = sandbox()
        self.args, _, self.ref = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.agent = self.args[0]

    def invoke(self, confirm=lambda _: True, scenario="accept", lang="English"):
        return r._review(*self.args, lang, scenario, confirm)

    def test_review_and_privacy(self):
        root = self.agent.root
        def snapshot():
            return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
        before = snapshot()
        reviews = []
        with patch("subprocess.Popen", side_effect=AssertionError), patch(
                "socket.socket", side_effect=AssertionError):
            for lang in r.TEXT:
                self.assertEqual(self.invoke(lambda v: reviews.append(v) is None, lang=lang),
                                 "SIMULATED_ACCEPTED")
                self.assertIn(r.TEXT[lang], reviews[-1])
                for secret in (str(root), d.ORIGIN, "test_demo.py", "a"*64):
                    self.assertNotIn(secret, reviews[-1])
        self.assertEqual(snapshot(), before)

    def test_refusal(self):
        self.assertEqual(self.invoke(lambda _: False), "DECLINED")
        self.assertEqual(self.invoke(lambda _: 1), "DECLINED")
        with patch.object(r.sys, "stdin", SimpleNamespace(isatty=lambda: False)):
            self.assertEqual(r.rehearse(*self.args), "DECLINED")

    def test_interruption(self):
        def cancel(_):
            raise KeyboardInterrupt
        self.assertEqual(self.invoke(cancel), "BLOCKED")

    def test_expiry(self):
        with patch.object(r, "time", SimpleNamespace(monotonic_ns=iter([0, 1, 2, 60*10**9]).__next__)):
            self.assertEqual(self.invoke(), "BLOCKED")

    def test_drift(self):
        def advance(_):
            self.ref.write_bytes((self.agent.root / ".git/refs/heads/demo").read_bytes())
            return True
        self.assertEqual(self.invoke(advance), "BLOCKED")

    def capture(self):
        with patch.object(r, "_consume_once", return_value=lambda: "held") as capture:
            self.assertEqual(self.invoke(), "held")
            return capture.call_args.args

    def test_concurrent_and_replay(self):
        args = self.capture()
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: r._consume_once(*args)(), range(2)))
        self.assertCountEqual(results, ["SIMULATED_ACCEPTED", "BLOCKED"])
        self.assertEqual(r._consume_once(*args)(), "BLOCKED")

    def test_tampering(self):
        args = self.capture()
        path = args[-2]
        path.write_bytes(path.read_bytes() + b" ")
        self.assertEqual(r._consume_once(*args)(), "BLOCKED")

    def test_outcome_write_failure(self):
        args = self.capture()
        with patch.object(r, "private_record", side_effect=OSError):
            self.assertEqual(r._consume_once(*args)(), "UNKNOWN")
        self.assertEqual(r._consume_once(*args)(), "BLOCKED")

    def test_missing_audit(self):
        args = self.capture()
        args[-2].unlink()
        self.assertEqual(r._consume_once(*args)(), "BLOCKED")

    def test_interrupted_claim(self):
        args = self.capture()
        args[-2].with_suffix(".spent").touch()
        self.assertEqual(r._consume_once(*args)(), "BLOCKED")

    def test_results(self):
        for case, status in [("reject", "SIMULATED_REJECTED"), ("timeout", "UNKNOWN"),
                             ("unknown", "UNKNOWN"), ("push", "BLOCKED")]:
            self.assertEqual(self.invoke(scenario=case), status)

    def test_recheck_failure_burns(self):
        args = self.capture()
        with patch.object(r, "preflight", side_effect=TimeoutError):
            self.assertEqual(r._consume_once(*args)(), "BLOCKED")
        self.assertEqual(r._consume_once(*args)(), "BLOCKED")
