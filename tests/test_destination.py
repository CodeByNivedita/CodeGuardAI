import os
import unittest
from unittest.mock import patch

from scripts.rehearsal_demo import c, d, fixture, sandbox


class DestinationTests(unittest.TestCase):
    def setUp(self):
        ctx = sandbox()
        self.args, self.git, self.ref = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.agent, self.target, self.sid, self.scope = self.args
        self.root = self.agent.root

    def blocked(self, *args):
        with self.assertRaises((ValueError, OSError)):
            d.preflight(*(args or self.args))

    def test_bare_and_branch(self):
        self.assertEqual(self.git("--git-dir=" + str(self.target.bare), "rev-parse",
                                  "--is-bare-repository"), b"true")
        self.assertEqual(d.preflight(*self.args)["changes"], [0, 0, 1])
        self.blocked(*self.args, "main")

    def test_remote_only(self):
        tracking = self.root / ".git/refs/remotes/origin/demo"
        base = tracking.read_bytes()
        self.ref.write_bytes((self.root / ".git/refs/heads/demo").read_bytes())
        self.blocked()
        self.assertEqual(tracking.read_bytes(), base)

    def test_missing_ref(self):
        self.ref.unlink()
        self.blocked()

    def test_ambiguous(self):
        (self.target.bare / "packed-refs").touch()
        self.blocked()

    def test_swap(self):
        (self.target.bare / "fixture-id").write_bytes(os.urandom(32))
        self.blocked()

    def test_origin(self):
        os.environ["CODEGUARD_PUSH_ORIGIN"] = "other"
        self.blocked()

    def test_index(self):
        self.git("add", "--", "test_demo.py")
        self.blocked()

    def test_history(self):
        tree = self.git("rev-parse", "HEAD^{tree}")
        fixture(self.root, b"new history")
        self.assertEqual(tree, self.git("rev-parse", "HEAD^{tree}"))
        self.blocked()

    def test_rules(self):
        with patch.object(c, "rules", return_value="changed"):
            self.blocked()

    def test_scope(self):
        with patch.object(c, "scan", return_value="a"*64):
            self.blocked(*self.args[:3], self.scope + "2")

    def test_receipt(self):
        path = c.receipt(self.agent.store, self.sid)
        path.write_bytes(path.read_bytes() + b" ")
        self.blocked()
        path.unlink()
        self.blocked()

    def test_unavailable(self):
        with patch.object(c, "scan", side_effect=FileNotFoundError):
            self.blocked()
        with patch.object(c, "scan", return_value="b"*64):
            self.blocked()
