"""Standalone simulation. Never import into a service or point at a real project."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from codeguard.execution.testguard import decode
from codeguard.modules import testguard, unified_agent as agent
from codeguard.verification import evidence
from codeguard.verification.session_summary import render, summary
from scripts.recovery_demo import Orchestrator, fake_response, offline

SOURCE = """def remaining(total: int, used: int) -> int:
    return total + used

def next_slot(n):
    return n + 1
"""
TESTS = """from warehouse.slots import remaining as free, next_slot

def test_next():
    assert next_slot(2) == 3

def test_partial():
    assert free(10, 3) == 7

def test_empty():
    assert free(10, 0) == 10
"""


def fixture(root):
    (root / "warehouse").mkdir(parents=True)
    (root / "warehouse/__init__.py").write_bytes(b"")
    (root / "warehouse/slots.py").write_bytes(SOURCE.encode())
    (root / "tests").mkdir()
    (root / "tests/test_slots.py").write_bytes(TESTS.encode())
    return Orchestrator(root, directory=root.parent / "audit")



def observation(first, discovery=False):
    data = [0 if first == "PASS" else 1, "MATCH", (["PASS", first, "PASS"] if discovery else [first, "PASS", "PASS"]), "8.4", "3.13"]
    return decode(json.dumps(data).encode(), 3, discovery)


def demo(interactive):
    print("OFFLINE SIMULATION | mock planner and worker | LIVE PUBLICATION BLOCKED")
    print("Interactive consent" if interactive else "Simulated consent on disposable files only")
    with TemporaryDirectory() as tmp, patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE="sha256:"+"a"*64):
        root = Path(tmp).resolve() / "project"
        controller = fixture(root)
        fixed = SOURCE.replace("+ used", "- used")
        steps = [observation("ASSERT", True), observation("EXPECTED"),
                 observation("PASS"), observation("PASS")]
        approvals = []

        def review(preview):
            approvals.append(True)
            print("SIMULATION | review", len(approvals))
            return agent.approve(preview) if interactive else True

        def respond(*_):
            response = fake_response(fixed.split("\n\n")[0] + "\n")
            return response.replace(b"Subtraction ki jagah addition", b"Addition ki jagah subtraction")

        with patch.object(evidence, "FORMAT", "offline.general.demo.v1"), patch.object(
                testguard, "execute", side_effect=steps) as worker:
            _, advice = agent.run(controller, "ask failing tests ka bug fix karo")
            if advice.status != "SUCCESS" or worker.called:
                return 1
            print("Ask | local only")
            _, result = agent.run(controller, "do failing tests ka verified fix apply karo",
                                  cloud=True, apply=True, confirm=review, progress=print,
                                  guard_factory=lambda: offline(respond))
            if result.status != "SUCCESS":
                print("Simulation stopped", result.status, result.reason)
                return 1
            report = summary(controller, result.session_id)
            print(render(report))
            if (report["kind"] != "APPLIED" or worker.call_count != 4 or len(approvals) != 4
                    or (root / "warehouse/slots.py").read_bytes() != fixed.encode()
                    or (root / "tests/test_slots.py").read_bytes() != TESTS.encode()):
                return 1
        if summary(controller, result.session_id)["proof"] != "INCONCLUSIVE":
            return 1
        print("Production proof reader rejected simulated evidence")
        return 0


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--interactive"]):
        sys.exit(2)
    try:
        sys.exit(demo(bool(sys.argv[1:])))
    except (Exception, KeyboardInterrupt):
        sys.exit("Simulation interrupted or unavailable")
