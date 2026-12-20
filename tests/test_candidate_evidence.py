import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codeguard.core.orchestrator import Orchestrator
from codeguard.verification import candidate as c
from scripts.candidate_demo import fixture, simulate, ENV, SCOPE, URL
from scripts.pushguard_demo import Offline, run


class CandidateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "project"
        self.root.mkdir()
        self.git = fixture(self.root)
        self.agent = Orchestrator(self.root, directory=self.root.parent / "audit")
        env = patch.dict(os.environ, ENV)
        env.start()
        self.addCleanup(env.stop)
        self.plan = c.snapshot(self.root, "demo", SCOPE)

    def invoke(self, confirm, sid=""):
        return c.run(self.agent, "demo", SCOPE, "Hinglish", confirm=confirm, sid=sid)

    def test_worktree_and_history(self):
        first = simulate(self.root)
        fixture(self.root, b"different")
        second = simulate(self.root)
        for key in ["tree", "export"]:
            self.assertEqual(first[key], second[key])
        for key in ["git", "history", "tip"]:
            self.assertNotEqual(first[key], second[key])

    def test_staged(self):
        self.git("add", "--", "test_demo.py")
        self.assertRaises(ValueError, c.snapshot, self.root, "demo", SCOPE)

    def test_destination(self):
        os.environ["CODEGUARD_PUSH_ORIGIN"] = URL.replace("example", "other")
        self.assertRaises(ValueError, c.snapshot, self.root, "demo", SCOPE)

    def test_scope(self):
        changed = c.snapshot(self.root, "demo", SCOPE + "2")
        self.assertNotEqual(changed[1]["scope"], self.plan[1]["scope"])
        for value in ["", SCOPE + "," + SCOPE, "test_other.py::test_sum"]:
            self.assertRaises(ValueError, c.snapshot, self.root, "demo", value)

    def test_no_live_tool(self):
        os.environ["CODEGUARD_GITLEAKS"] = ""
        self.assertNotEqual(self.invoke(lambda _: self.fail()).status, "SUCCESS")
        self.assertRaises(ValueError, c.pushguard._scan, self.root, "demo",
                          expected=self.plan[0], scanner=Offline())

    def test_decline(self):
        with patch.object(c, "scan", return_value="a"*64), patch.object(c.testguard, "execute") as execute:
            self.assertEqual(self.invoke(lambda _: False).status, "APPROVAL_DECLINED")
            execute.assert_not_called()

    def test_drift_during_consent(self):
        def approve(text):
            self.git("add", "--", "test_demo.py")
            return True
        with patch.object(c, "scan", return_value="a"*64), patch.object(c.testguard, "execute") as execute:
            self.assertNotEqual(self.invoke(approve).status, "SUCCESS")
            execute.assert_not_called()

    def test_runner_failure(self):
        with patch.object(c, "scan", return_value="a"*64), patch.object(
                c.testguard, "execute", return_value={"status": "TIMEOUT"}) as execute:
            self.assertNotEqual(self.invoke(lambda _: True).status, "SUCCESS")
            execute.assert_called_once_with(self.plan[2], self.plan[3], 1)
            self.assertFalse(list(self.agent.store.directory.glob("candidate-*")))

    def test_private_preview(self):
        def contents():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        before = contents()
        with patch("subprocess.Popen", side_effect=AssertionError):
            for lang in ["Hindi", "Hinglish", "English"]:
                ok, text = run(self.root, preview=True, language=lang)
                self.assertFalse(ok)
                self.assertIn("BLOCKED", text)
                self.assertNotIn(URL, text)
                self.assertNotIn("test_demo.py", text)
        self.assertEqual(before, contents())

    def test_missing_or_repair(self):
        sid = "a"*32
        self.assertNotEqual(self.invoke(None, sid).status, "SUCCESS")
        self.agent.store.migrate()
        for kind in ["PROPOSAL", "RESTORED", "APPLIED"]:
            with patch.object(c.sp, "load", return_value=dict(format="codeguard.repair.v2", kind=kind)):
                self.assertNotEqual(self.invoke(None, sid).status, "SUCCESS")

    def test_authenticated_local_roundtrip(self):
        # Isolated test format, never issue a usable live receipt.
        with patch.object(c, "FORMAT", "SIMULATION"), patch.object(c, "scan", return_value="a"*64), patch.object(
                c.testguard, "execute", return_value=c.testguard.decode(b'[0,"MATCH",["PASS"],"8.4","3.13"]', 1)) as exe:
            result = self.invoke(lambda _: True)
            self.assertEqual(result.status, "SUCCESS")
            sid = result.session_id
            self.assertEqual(self.invoke(None, sid).status, "SUCCESS")
            exe.assert_called_once()
            with patch.object(c, "scan", return_value="b"*64):
                self.assertNotEqual(self.invoke(None, sid).status, "SUCCESS")
            path = c.receipt(self.agent.store, sid)
            path.write_bytes(path.read_bytes() + b" ")
            self.assertNotEqual(self.invoke(None, sid).status, "SUCCESS")
