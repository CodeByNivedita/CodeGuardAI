import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from scripts import mvp_package as pkg


class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.wheel = self.work / "codeguard_ai-0.1.0-py3-none-any.whl"
        self.files = {"codeguard/cli.py": b"ok"}
        self.meta = "codeguard_ai-0.1.0.dist-info/"
        self.entries = dict(self.files)
        for name in ("RECORD", "METADATA", "WHEEL"):
            self.entries[self.meta + name] = b"fixture"
        self.entries[self.meta + "entry_points.txt"] = b"[console_scripts]\ncodeguard = codeguard.cli:app"

    def verify(self):
        with ZipFile(self.wheel, "w") as z:
            for name, data in self.entries.items():
                z.writestr(name, data)
        pkg.verify(self.wheel, self.files)

    def test_layout(self):
        self.verify()

    def test_extra_or_unsafe(self):
        for name in ("../other", ".env", "tests/demo.py", "codeguard/extra.py",
                     "codeguard/CLI.py", self.meta + "private.log"):
            self.entries[name] = b"unexpected"
            with self.assertRaises(ValueError):
                self.verify()
            del self.entries[name]

    def test_missing_and_modified(self):
        del self.entries["codeguard/cli.py"]
        with self.assertRaises(ValueError):
            self.verify()
        self.entries["codeguard/cli.py"] = b"modified"
        with self.assertRaises(ValueError):
            self.verify()

    def test_wrong_entry(self):
        self.entries[self.meta + "entry_points.txt"] = b"[console_scripts]\ncodeguard = other:main"
        with self.assertRaises(ValueError):
            self.verify()

    def test_smoke_contract(self):
        with patch.object(pkg, "run") as call:
            pkg.smoke(self.work, self.wheel, self.work)
        commands = [list(map(str, c.args[0])) for c in call.call_args_list]
        self.assertIn("--no-index", commands[1])
        self.assertIn("--only-binary=:all:", commands[1])
        self.assertIn("check", commands[2])
        self.assertEqual(commands[-1][1:], ["push", "--branch", "demo"])
        self.assertEqual(call.call_args_list[-1].kwargs["expected"], 3)
        self.assertTrue(all(c.args[1] == self.work for c in call.call_args_list))

    def test_child_environment(self):
        with patch.dict(pkg.os.environ, {"CODEGUARD_LLM_API_KEY": "private marker"}), \
                patch.object(pkg.subprocess, "run", return_value=SimpleNamespace(
                    returncode=0, stdout=b"unexpected")) as call:
            with self.assertRaises(ValueError):
                pkg.run(["demo"], self.work, marker=b"required")
        self.assertNotIn("CODEGUARD_LLM_API_KEY", call.call_args.kwargs["env"])

    def test_failure_is_redacted(self):
        with patch.object(pkg, "build", side_effect=OSError("private marker")), \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(pkg.main(["--check"]), 1)
            self.assertEqual(pkg.main(["--publish"]), 2)
        self.assertNotIn("private marker", out.getvalue())

    def test_workflow_limits(self):
        text = (pkg.ROOT / ".github/workflows/mvp-windows.yml").read_text()
        for token in ("contents: read", "persist-credentials: false", "--smoke", "windows-latest"):
            self.assertIn(token, text)
        for token in ("pull_request_target", "secrets.", "upload-artifact", "write-all"):
            self.assertNotIn(token, text)
