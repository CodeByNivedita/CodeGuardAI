import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from codeguard.verification import environment_report as report


class InventoryTests(unittest.TestCase):
    def test_missing_core_is_incomplete(self):
        with patch.object(report.metadata, "version", side_effect=report.metadata.PackageNotFoundError), \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(report.main(["--json"]), 1)
        self.assertEqual(json.loads(out.getvalue())["packages"]["typer"], "MISSING")

    def test_no_disclosure_or_tools(self):
        with patch.object(report.metadata, "version", side_effect=RuntimeError("private marker")), \
                patch("subprocess.Popen") as process, patch("socket.socket") as network, \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(report.main([]), 1)
        process.assert_not_called()
        network.assert_not_called()
        self.assertNotIn("private marker", out.getvalue())
        self.assertIn("UNKNOWN", out.getvalue())

    def test_present_is_not_authority(self):
        with patch.object(report.metadata, "version", return_value="private marker"), \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(report.main(["--json"]), 0)
        data = json.loads(out.getvalue())
        self.assertNotIn("private marker", out.getvalue())
        self.assertEqual(data["publication"], "BLOCKED")
        self.assertEqual(data["integrated_docker"], "PENDING")
        self.assertEqual(data["pinned_gitleaks"], "PENDING")
        self.assertEqual(data["compatibility"], "UNVERIFIED")

    def test_unknown_arguments(self):
        self.assertEqual(report.main(["--install"]), 2)
