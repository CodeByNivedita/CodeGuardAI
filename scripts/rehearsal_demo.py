"""Disposable trusted fixture setup only. Run as a standalone process."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import tempfile
from unittest.mock import patch

from codeguard.core.orchestrator import Orchestrator
from codeguard.verification import candidate as c, destination as d, rehearsal as r
from scripts.candidate_demo import ENV, SCOPE, fixture, simulate


@contextmanager
def sandbox():
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, ENV):
        folder = Path(tmp).resolve()
        root = folder / "project"
        root.mkdir()
        git = fixture(root)
        bare = folder / "target.git"
        (bare / "refs/heads").mkdir(parents=True)
        (bare / "config").write_bytes(d.CONFIG)
        (bare / "HEAD").write_bytes(b"ref: refs/heads/demo\n")
        (bare / "fixture-id").write_bytes(os.urandom(32))
        ref = bare / "refs/heads/demo"
        ref.write_bytes((root / ".git/refs/remotes/origin/demo").read_bytes())
        shutil.copytree(root / ".git/objects", bare / "objects")
        (bare / "objects/pack").rmdir()
        target = d.Fixture.provision(bare)
        agent = Orchestrator(root, directory=folder / "audit")

        def scan(project, branch, plan):
            if simulate(project) != plan[1]:
                raise ValueError("simulation mismatch")
            return "a" * 64

        result = c.testguard.decode(b'[0,"MATCH",["PASS"],"8.4","3.13"]', 1)
        with patch.object(c, "FORMAT", "SIMULATION"), patch.object(c, "scan", scan), patch.object(
                c.testguard, "execute", return_value=result):
            check = c.run(agent, "demo", SCOPE, "English", confirm=lambda _: True)
            if check.status != "SUCCESS":
                raise RuntimeError("Fixture setup failed")
            yield (agent, target, check.session_id, SCOPE), git, ref


if __name__ == "__main__":
    print("SIMULATION | mock scanner and tests | LIVE PUBLICATION BLOCKED")
    with sandbox() as (args, git, ref):
        status = r.rehearse(*args, language="Hinglish")
        print(status)
        if status not in ("DECLINED", "SIMULATED_ACCEPTED"):
            raise RuntimeError("Rehearsal incomplete")
        ref.write_bytes((args[0].root / ".git/refs/heads/demo").read_bytes())
        if r.rehearse(*args) != "BLOCKED":
            raise RuntimeError("Stale fixture accepted")
        print("Independent fixture advanced | unchanged tracking | BLOCKED")
