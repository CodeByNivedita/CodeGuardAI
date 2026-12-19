"""Real disposable Git index and trees. No network, live receipt or test execution."""
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

from codeguard.verification import candidate
from scripts.pushguard_demo import Offline, URL, MARK, run

SCOPE = "test_demo.py::test_sum"
SOURCE = b"def test_sum():\n    assert 1 + 1 == 2\n"
ENV = dict(CODEGUARD_PUSH_ORIGIN=URL, CODEGUARD_TESTGUARD_IMAGE="sha256:" + "a"*64)


def fixture(root, message=b"change"):
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "TEMP", "TMP") if k in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, HOME=str(root))

    def git(*args, data=b""):
        return subprocess.run(["git", "-c", "core.autocrlf=false", *args], input=data,
                              cwd=root, env=env, check=True, capture_output=True).stdout.strip()

    if not (root / ".git").exists():
        git("init", "--template=", "-b", "demo")
        git("remote", "add", "origin", URL)
    person = b"Demo <demo@example.invalid> 1700000000 +0000\n"
    parent = b""
    for content, ref in [(b"def test_sum():\n    assert False\n", "refs/remotes/origin/demo"),
                         (SOURCE, "refs/heads/demo")]:
        (root / "test_demo.py").write_bytes(content)
        git("add", "--", "test_demo.py")
        tree = git("write-tree")
        body = (b"tree " + tree + b"\n" + parent + b"author " + person + b"committer "
                + person + b"\n" + (message if parent else b"base") + b"\n")
        oid = git("hash-object", "-w", "-t", "commit", "--stdin", data=body)
        git("update-ref", ref, oid.decode())
        parent = b"parent " + oid + b"\n"
    (root / "test_demo.py").write_bytes(MARK)
    return git


def simulate(root):
    plan = candidate.snapshot(root, "demo", SCOPE)
    files, checks, _ = json.loads(plan[2])
    if checks != [SCOPE] or base64.b64decode(files[0][1]) != SOURCE or len(files) != 1:
        raise RuntimeError("Wrong export")
    if not run(root, scanner=Offline())[0] or run(root, preview=True)[0]:
        raise RuntimeError("Wrong scan or preview result")
    candidate.passed(candidate.testguard.decode(b'[0,"MATCH",["PASS"],"8.4","3.13"]', 1), 1)
    return plan[1]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, ENV):
        root = Path(tmp).resolve()
        git = fixture(root)
        first = simulate(root)
        fixture(root, b"other history")
        second = simulate(root)
        if first["tree"] != second["tree"] or first["history"] == second["history"]:
            raise RuntimeError("History binding failed")
        git("add", "--", "test_demo.py")
        try:
            candidate.snapshot(root, "demo", SCOPE)
        except ValueError:
            print("REAL disposable Git | committed export, history drift and staged mismatch OK")
            print("SIMULATED scanner and TestGuard | no live receipt | publication blocked")
        else:
            raise RuntimeError("Staged mismatch accepted")
