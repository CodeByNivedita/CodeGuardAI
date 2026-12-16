"""Run via pytest or the standard library unittest runner."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codeguard.modules import code_intelligence as ci
from codeguard.security import source_reader as sr
from codeguard.security.inventory import identity


class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.expected = identity(self.root)

    def write(self, name, data=""):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
        return p

    def scan(self):
        return ci.inspect_code(self.root, self.expected)

    def test_empty_unsupported(self):
        self.assertEqual(self.scan().status, "empty")
        self.write("ui/package.json", '{"dependencies":{"react":"18"}}')
        self.write("ui/page.tsx")
        r = self.scan()
        self.assertEqual(r.status, "unsupported")
        self.assertIn("React declared", r.inventory.model_dump_json())

    def test_alias_and_main(self):
        self.write("pkg/__main__.py", 'from fastapi import FastAPI as Web\napp = Web()\nif __name__ == "__main__": pass')
        rows = self.scan().entries
        self.assertEqual([(e.rule, e.line) for e in rows],
                         [("main module", None), ("FastAPI candidate", 2), ("main guard", 3)])
        self.assertEqual(rows[1].binding_line, 1)

    def test_shadow(self):
        self.write("a.py", "import fastapi as f\nx=f.FastAPI()\nf=None\ny=f.FastAPI()")
        self.write("b.py", "from fastapi import FastAPI\ndef FastAPI(): pass\nx=FastAPI()")
        self.assertEqual([e.path for e in self.scan().entries], ["a.py"])

    def test_nested_src(self):
        self.write("api/requirements.txt")
        self.write("api/src/pkg/sub/run.py", "from .. import util\nfrom pkg.util import fn\nimport pkg.util")
        self.write("api/src/pkg/util.py")
        self.write("pkg/util.py")
        r = self.scan()
        self.assertEqual(len(r.imports), 3)
        self.assertTrue(all(e.target == "api/src/pkg/util.py" and e.component == "api" for e in r.imports))
        self.assertEqual(r, self.scan())

    def test_ambiguity_and_dynamic(self):
        self.write("a.py", "import b\nif True: import missing\n__import__('sensitive')\nfrom . import lost")
        self.write("b.py")
        self.write("src/b.py")
        r = self.scan()
        self.assertEqual([e.status for e in r.imports],
                         ["ambiguous", "external or unknown", "dynamic", "unresolved local"])
        self.assertTrue(r.imports[1].conditional)
        self.assertNotIn("sensitive", r.model_dump_json())

    def test_privacy_and_no_execution(self):
        marker = self.root / "side_effect"
        self.write("one.py", f"open({str(marker)!r},'w')\nimport private_secret\nx='hidden_value'")
        self.write("two.py", "broken hidden_value !")
        before = set(self.root.iterdir())
        out = self.scan().model_dump_json()
        self.assertEqual(before, set(self.root.iterdir()))
        for value in ("hidden_value", "private_secret", str(self.root), "side_effect"):
            self.assertNotIn(value, out)

    def test_partial(self):
        for name, data in [("bad", b"\xff"), ("syntax", "def :"), ("large", b"x" * (sr.EACH + 1)),
                           ("deep", "(" * 90 + ")" * 90), ("ok", "import os")]:
            self.write(name + ".py", data)
        r = self.scan()
        self.assertEqual(r.status, "partial")
        self.assertEqual(r.files_parsed, 1)
        self.assertEqual({g.rule for g in r.gaps}, {"encoding", "syntax", "parser limit"})
        self.assertEqual(r.imports[0].module, "os")

    def test_link(self):
        source = self.write("a.py", "import never")
        os.link(source, self.root / "b.py")
        self.assertEqual(self.scan().files_read, 0)

    def test_symlink(self):
        p = self.write("hidden.txt", "import never")
        try:
            (self.root / "a.py").symlink_to(p)
        except OSError:
            self.skipTest("Symlink unavailable")
        self.assertEqual(self.scan().files_read, 0)

    def test_swapped(self):
        self.write("a.py", "import never")
        original = sr.read_manifest

        def swap(path, *args):
            path.rename(path.with_suffix(".old"))
            path.write_text("import other")
            return original(path, *args)

        with patch.object(sr, "read_manifest", swap):
            self.assertEqual(self.scan().files_read, 0)

    def test_root(self):
        with self.assertRaises(PermissionError):
            ci.inspect_code(self.root, (-1, -1))

    def test_exclusions(self):
        for name in (".env.py", "config.py", "secrets/x.py", "node_modules/x.py", "dist/y.py", "runtime/a.py"):
            self.write(name, "import never")
        self.assertEqual(self.scan().files_read, 0)

    def test_timeout(self):
        self.write("a.py", "import never")
        with patch.object(ci.subprocess, "run", side_effect=subprocess.TimeoutExpired("hidden", 1)):
            self.assertEqual(self.scan().gaps[0].rule, "parser limit")

    def test_limits(self):
        self.write("a.py", "import os, sys")
        self.write("b.py")
        with patch.object(sr, "FILES", 1), patch.object(ci, "EDGES", 1):
            r = self.scan()
            self.assertEqual((r.files_read, len(r.imports), r.status), (1, 1, "partial"))

    def test_relative_missing(self):
        self.write("pkg/__init__.py")
        self.write("pkg/main.py", "from . import absent")
        self.assertEqual(self.scan().imports[0].status, "unresolved local")

    def test_importlib_alias(self):
        self.write("a.py", "import importlib as m\na=m.import_module('hidden')")
        row = self.scan().imports[-1]
        self.assertEqual(row.status, "dynamic")
        self.assertFalse(row.conditional)

    def test_read_failure(self):
        self.write("bad.py")
        with patch.object(sr, "read_manifest", side_effect=PermissionError):
            self.assertEqual(self.scan().status, "partial")

    def test_windows_junction(self):
        if os.name != "nt":
            self.skipTest("Windows junction")
        with tempfile.TemporaryDirectory() as other:
            (Path(other) / "x.py").write_text("import never")
            link = self.root / "junction"
            import _winapi
            _winapi.CreateJunction(other, str(link))
            try:
                self.assertEqual(self.scan().files_read, 0)
            finally:
                link.rmdir()
