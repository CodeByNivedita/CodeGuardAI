"""Offline only. Never import from the operator entry points."""
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from scripts import validate_candidate as v


def demo():
    pair = tuple("sha256:" + ch * 64 for ch in "ab")
    env = dict(CODEGUARD_PUSH_ORIGIN=v.d.ORIGIN, CODEGUARD_TESTGUARD_IMAGE=pair[0],
               CODEGUARD_TESTGUARD_DESCRIPTOR=pair[1])
    result = v.c.testguard.decode(b'[0,"MATCH",["PASS"],"8.4","3.13"]', 1)
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, env):
        agent, target = v.fixture(Path(tmp))
        with patch.object(v.c, "scan", return_value="a"*64), patch.object(
                v.c.testguard, "execute", return_value=result):
            with patch.object(v.c, "FORMAT", "SIMULATION"):
                check = v.c.run(agent, "demo", v.SCOPE, "English", confirm=lambda _: True)
                if check.status != "SUCCESS":
                    raise RuntimeError("simulation incomplete")
                args = agent, target, check.session_id, v.SCOPE
                if v.r._review(*args, "English", "accept", lambda _: True) != "SIMULATED_ACCEPTED":
                    raise RuntimeError("simulation failed")
            try:
                v.d.preflight(*args)
            except ValueError:
                return "SIMULATION | mock scanner + Docker + approvals | test receipt rejected | push blocked"
            raise RuntimeError("simulation receipt accepted")


if __name__ == "__main__":
    print(demo())
