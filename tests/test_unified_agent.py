import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from codeguard.modules import unified_agent as a
from scripts.agent_demo import fixture, observation, testguard, SOURCE


class UnifiedTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "project"
        self.controller = fixture(self.root)
        env = patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE="sha256:"+"a"*64)
        env.start()
        self.addCleanup(env.stop)

    def test_languages(self):
        for text, stage in (("do diagnose addition", "diagnose"),
                            ("do addition ka bug fix karo", "proposal"),
                            ("do जोड़ का सत्यापित सुधार लागू करो", "apply"),
                            ("fix addition", "ask"), ("ask do fix addition", "ask")):
            self.assertEqual(a.classify(text)[0], stage)

    def test_local_only(self):
        factory, review = Mock(), Mock()
        with patch.object(testguard, "execute") as worker:
            for text in ("fix addition", "ask जोड़ की गलती ठीक करो", "addition ka bug fix karo"):
                stage, out = a.run(self.controller, text, guard_factory=factory, confirm=review)
                self.assertEqual((stage, out.status), ("ask", "SUCCESS"))
            worker.assert_not_called()
        factory.assert_not_called()
        review.assert_not_called()

    def test_no_fallback(self):
        factory = Mock()
        for request in ("do", "", "do fix addition?", "do git push", "do not fix addition",
                        "do fix addition; ls", "do fix addition\nyes", "x"*257):
            self.assertEqual(a.run(self.controller, request, cloud=True,
                                   guard_factory=factory)[1].status, "INVALID_INPUT")
        factory.assert_not_called()

    def test_flags_cannot_escalate(self):
        factory = Mock()
        for request, cloud, apply in (("fix addition", True, True), ("do fix addition", False, False),
                                      ("do diagnose addition", True, False),
                                      ("do apply the verified fix for addition", True, False),
                                      ("do fix addition", True, True)):
            self.assertEqual(a.run(self.controller, request, cloud=cloud, apply=apply,
                                   guard_factory=factory)[1].status, "DENIED")
        factory.assert_not_called()

    def test_refusal(self):
        with patch.object(testguard, "execute") as worker:
            for value in (1, False):
                out = a.run(self.controller, "do diagnose addition", confirm=lambda _: value)[1]
                self.assertEqual(out.status, "CANCELLED")
            worker.assert_not_called()
        self.assertEqual((self.root / "calc.py").read_bytes(), SOURCE.encode())

    def test_expired(self):
        with patch.object(a, "monotonic", side_effect=[0, 1, 301]), patch.object(
                testguard, "execute") as worker:
            result = a.run(self.controller, "do diagnose addition", confirm=lambda _: True)[1]
            self.assertEqual(result.status, "CANCELLED")
            worker.assert_not_called()

    def test_diagnosis(self):
        with patch.object(testguard, "execute", side_effect=[
                observation("ASSERT", True), observation("EXPECTED")]) as worker:
            result = a.run(self.controller, "do जोड़ की जाँच करो", confirm=lambda _: True)[1]
            self.assertEqual(result.status, "SUCCESS")
            self.assertEqual(worker.call_count, 2)

    def test_step_token(self):
        with patch.object(a.sys, "stdin", Mock(isatty=lambda: True)), patch.object(
                a.sys, "stdout", Mock(isatty=lambda: True)), patch.object(
                a.secrets, "token_hex", return_value="12345678"):
            for reply in ("yes\n", "12345678 extra\n", "12345678", "12345678\n"):
                a.sys.stdin.readline.return_value = reply
                self.assertEqual(a.approve("review"), reply == "12345678\n")

    def test_cli(self):
        try:
            from typer.testing import CliRunner
            from codeguard.cli import app
        except ModuleNotFoundError as exc:
            if exc.name in ("typer", "rich"):
                self.skipTest("CLI dependencies unavailable")
            raise
        runner = CliRunner()
        for command in ("agent", "agent-report"):
            self.assertEqual(runner.invoke(app, [command, "--help"]).exit_code, 0)
        with patch("codeguard.cli._interactive", return_value=False):
            self.assertEqual(runner.invoke(app, ["agent", "do diagnose addition"]).exit_code, 3)
        with patch("codeguard.cli.Orchestrator", return_value=self.controller):
            result = runner.invoke(app, ["agent", "ask addition ka bug fix karo"])
            self.assertEqual(result.exit_code, 0)
            self.assertIn("LIVE PUBLICATION BLOCKED", result.output)
            result = runner.invoke(app, ["agent-report", "invalid", "--json"])
            self.assertEqual(result.exit_code, 1)
            self.assertIn("INCONCLUSIVE", result.output)
