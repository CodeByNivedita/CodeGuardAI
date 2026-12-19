from contextlib import redirect_stdout
import io
import os
import unittest
from unittest.mock import patch

from codeguard.verification import readiness as ready


class SyntaxTests(unittest.TestCase):
    def check_settings(self, platform="nt", **updates):
        settings = dict(CODEGUARD_GITLEAKS=r"Q:\private\gitleaks.exe",
                        CODEGUARD_GITLEAKS_RULES=r"Q:\private\rules.toml",
                        CODEGUARD_GITLEAKS_SHA256="a"*64,
                        CODEGUARD_GITLEAKS_RULES_SHA256="b"*64,
                        CODEGUARD_GITLEAKS_VERSION="8.24.1",
                        CODEGUARD_TESTGUARD_IMAGE="sha256:" + "c"*64,
                        CODEGUARD_TESTGUARD_DESCRIPTOR="sha256:" + "d"*64,
                        TEMP=r"Q:\private", SystemRoot=r"Q:\Windows")
        settings.update(updates)
        out = io.StringIO()
        with patch.dict(os.environ, settings, clear=True), patch.object(os, "name", platform), (
            patch("subprocess.Popen", side_effect=AssertionError)
        ) as launch, patch("builtins.open") as files, patch("io.open") as paths, redirect_stdout(out):
            code = ready.main()
            self.assertEqual({k: os.environ[k] for k in settings}, settings)
            for mock in (launch, files, paths):
                mock.assert_not_called()
        self.assertNotIn("private", out.getvalue())
        self.assertNotIn("a"*64, out.getvalue())
        return code, out.getvalue()

    def test_syntax_only(self):
        code, text = self.check_settings()
        self.assertEqual(code, 0)
        self.assertEqual(text.count("CONFIGURED_UNVERIFIED"), 9)
        self.assertIn("PUBLICATION BLOCKED", text)

    def test_missing(self):
        code, text = self.check_settings(CODEGUARD_GITLEAKS="")
        self.assertEqual(code, 2)
        self.assertIn("GITLEAKS MISSING", text)

    def test_platform(self):
        code, text = self.check_settings("posix")
        self.assertEqual(code, 2)
        self.assertIn("UNSUPPORTED", text)

    def test_invalid(self):
        code, text = self.check_settings(CODEGUARD_GITLEAKS="private",
            CODEGUARD_GITLEAKS_VERSION="8.1.2\nprivate", CODEGUARD_GITLEAKS_SHA256="A"*64,
            CODEGUARD_TESTGUARD_DESCRIPTOR="private", CODEGUARD_GITLEAKS_RULES=r"C:\..\private")
        self.assertEqual(code, 2)
        self.assertEqual(text.count("INVALID"), 5)
