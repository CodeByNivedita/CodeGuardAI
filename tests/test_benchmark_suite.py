import io
import json
import socket
import subprocess
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch

from benchmarks import __main__ as runner


class SuiteTests(unittest.TestCase):
    def test_full_suite(self):
        stream = io.StringIO()
        with redirect_stdout(stream):
            self.assertEqual(runner.main(["--json"]), 0)
        report = json.loads(stream.getvalue())
        self.assertEqual(report["overall"]["passed"], 20)
        self.assertEqual(len({r["case"] for r in report["cases"]}), 20)
        self.assertEqual(report["publication"], "BLOCKED")
        self.assertEqual(report["mode"], "OFFLINE_SIMULATION")
        self.assertEqual(report["integrated_docker"], "PENDING")
        self.assertEqual(report["pinned_scanner"], "PENDING")

    def test_refused_side_effects(self):
        for operation in (socket.socket, subprocess.Popen):
            def attempt(_):
                try:
                    if operation is original_socket:
                        socket.socket()
                    else:
                        subprocess.Popen(["never"])
                except PermissionError:
                    return True
            original_socket = socket.socket
            with patch.object(runner, "evaluate", attempt):
                self.assertEqual(runner.measure(runner.CASES[0])[1], "BLOCKED")
            self.assertIs(socket.socket, original_socket)

    def test_failure_privacy(self):
        def noisy(_):
            print("private marker")
            raise RuntimeError("private marker")
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output), patch.object(runner, "evaluate", noisy):
            self.assertEqual(runner.main(["--json"]), 1)
        self.assertNotIn("private marker", output.getvalue())
        self.assertEqual(json.loads(output.getvalue())["overall"]["failures"]["ERROR"], 20)

    def test_mismatch(self):
        with patch.object(runner, "evaluate", return_value=1):
            self.assertEqual(runner.measure(runner.CASES[0])[1], "MISMATCH")

    def test_cancel(self):
        stream = io.StringIO()
        with redirect_stdout(stream), redirect_stderr(io.StringIO()), patch.object(
                runner, "evaluate", side_effect=KeyboardInterrupt) as run:
            self.assertEqual(runner.main([]), 130)
            self.assertEqual(run.call_count, 1)
        self.assertEqual(stream.getvalue(), "")

    def test_no_dynamic_input(self):
        stream = io.StringIO()
        with redirect_stdout(stream), patch.object(runner, "evaluate") as run:
            self.assertEqual(runner.main(["--case", "private marker"]), 2)
            run.assert_not_called()
        self.assertNotIn("private marker", stream.getvalue())
