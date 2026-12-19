"""Standalone only. All repository data is constructed locally without Git commands."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import zlib

from codeguard.core.orchestrator import Orchestrator
from codeguard.execution.sandbox import docker_call
from codeguard.modules.push_snapshot import require
from codeguard.verification import candidate as c, destination as d, rehearsal as r
from codeguard.verification.compatibility import diagnose, temp_root

SCOPE = "test_demo.py::test_sum"
SOURCE = b"def test_sum():\n    assert 1 + 1 == 2\n"


def fixture(folder):
    root = folder / "project"
    git = root / ".git"
    bare = folder / "target.git"
    root.mkdir()
    git.mkdir()
    bare.mkdir()

    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def obj(kind, body):
        wire = kind + b" " + str(len(body)).encode() + b"\0" + body
        oid = hashlib.sha1(wire).hexdigest()
        write(git / "objects" / oid[:2] / oid[2:], zlib.compress(wire))
        return oid

    write(git / "config", ('[core]\nrepositoryformatversion = 0\nbare = false\n[remote "origin"]\n'
                           f'url = {d.ORIGIN}\nfetch = +refs/heads/*:refs/remotes/origin/*\n').encode())
    head = b"ref: refs/heads/demo\n"
    write(git / "HEAD", head)
    parent = ""
    person = "Demo <demo@example.invalid> 1700000000 +0000"
    for data in (b"def test_sum():\n    assert False\n", SOURCE):
        blob = obj(b"blob", data)
        tree = obj(b"tree", b"100644 test_demo.py\0" + bytes.fromhex(blob))
        commit = obj(b"commit", (f"tree {tree}\n{parent}author {person}\ncommitter {person}\n\nedit\n").encode())
        ref = (commit + "\n").encode()
        if not parent:
            write(bare / "refs/heads/demo", ref)
            write(git / "refs/remotes/origin/demo", ref)
        parent = f"parent {commit}\n"
    write(git / "refs/heads/demo", ref)
    entry = (bytes(24) + (0o100644).to_bytes(4, "big") + bytes(12)
             + bytes.fromhex(blob) + b"\x00\x0ctest_demo.py\0")
    raw = b"DIRC\0\0\0\2\0\0\0\1" + entry + bytes(-len(entry) % 8)
    write(git / "index", raw + hashlib.sha1(raw).digest())
    write(root / "test_demo.py", SOURCE)
    write(bare / "config", d.CONFIG)
    write(bare / "HEAD", head)
    write(bare / "fixture-id", os.urandom(32))
    shutil.copytree(git / "objects", bare / "objects")
    return Orchestrator(root, directory=folder / "audit"), d.Fixture.provision(bare)


def evidence():
    pair = tuple(os.environ.get("CODEGUARD_TESTGUARD_" + key, "")
                 for key in ("IMAGE", "DESCRIPTOR"))
    require(all(re.fullmatch("sha256:[0-9a-f]{64}", value) for value in pair))
    return pair


def matches(pair):
    def inspect(call):
        result = call(["image", "inspect", "--format", "{{.Id}} {{.Descriptor.digest}}", pair[0]])
        return (result.returncode == 0 and result.stdout.split() ==
                [value.encode("ascii") for value in pair])
    return evidence() == pair and docker_call(inspect) is True


def consent(review):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        return False
    print(review)
    return input("Approve local image inspection and isolated test with DOCKER > ") == "DOCKER"


def validate(folder, pair):
    agent, target = fixture(folder)
    gate = "CANDIDATE_INCONCLUSIVE"

    def approve(review):
        nonlocal gate
        if not consent(review):
            return False
        gate = "IMAGE_CHECK_INCONCLUSIVE"
        require(matches(pair))
        gate = "CANDIDATE_INCONCLUSIVE"
        return True

    result = c.run(agent, "demo", SCOPE, "Hinglish", confirm=approve)
    if result.status == "APPROVAL_DECLINED":
        return "DECLINED"
    if result.status != "SUCCESS":
        return gate
    if not matches(pair):
        return "IMAGE_RECHECK_INCONCLUSIVE"
    args = agent, target, result.session_id, SCOPE
    d.preflight(*args)
    return r.rehearse(*args, language="Hinglish")


def main():
    stage = "PREREQUISITES"
    try:
        status = diagnose()
        if status != "SCANNER_OBSERVED_PASS":
            return status
        print(status)
        if not all(os.environ.get("CODEGUARD_TESTGUARD_" + k) for k in ("IMAGE", "DESCRIPTOR")):
            return "IMAGE_EVIDENCE_PENDING"
        pair = evidence()
        base = temp_root()
        tempfile.tempdir = str(base)
        os.environ["CODEGUARD_PUSH_ORIGIN"] = d.ORIGIN
        stage = "FIXTURE_OR_PREFLIGHT"
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            outcome = validate(Path(tmp), pair)
            stage = "CLEANUP"
        return outcome
    except (KeyboardInterrupt, EOFError):
        return "CANCELLED"
    except Exception:
        return stage + "_INCONCLUSIVE"


if __name__ == "__main__":
    result = main()
    print(result, "| LIVE PUBLICATION BLOCKED")
    raise SystemExit(0 if result == "SIMULATED_ACCEPTED" else 2)
