import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from scripts import mvp_demo as cli


class LauncherTests(unittest.TestCase):
    def invoke(self, *args):
        output, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            code = cli.main(list(args))
        return code, output.getvalue(), errors.getvalue()

    def test_json(self):
        code, out, _ = self.invoke("--json")
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["schema"], "codeguard.mvp.v1")
        self.assertEqual(report["mode"], "OFFLINE_SIMULATION")
        self.assertNotIn("session_id", out)

    def test_dashboard_format(self):
        code, out, _ = self.invoke("--benchmark-json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["schema"], "codeguard.offline.v1")

    def test_plain(self):
        code, out, _ = self.invoke()
        self.assertEqual(code, 0)
        for label in ("OFFLINE_PASS", "LIVE PUBLICATION BLOCKED", "20/20", "temporary fixture"):
            self.assertIn(label, out)

    def test_no_arguments_for_live_work(self):
        with patch.object(cli, "validate") as check:
            for flag in ("--apply", "--cloud", "--publish", "--output"):
                self.assertEqual(self.invoke(flag)[0], 2)
            check.assert_not_called()

    def test_cancel(self):
        with patch.object(cli, "validate", side_effect=KeyboardInterrupt):
            self.assertEqual(self.invoke("--json")[:2], (130, ""))

    def test_hidden_error(self):
        with patch.object(cli, "validate", side_effect=ValueError("private marker")):
            code, out, err = self.invoke()
        self.assertEqual(code, 1)
        self.assertNotIn("private marker", out + err)

    def test_no_partial_dashboard_output(self):
        with patch.object(cli, "validate", return_value={"result": "INCOMPLETE", "benchmark": None}):
            self.assertEqual(self.invoke("--benchmark-json")[:2], (1, ""))
