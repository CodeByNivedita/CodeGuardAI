"""Standalone offline checks. Never call inside a service or a concurrent worker."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from benchmarks.__main__ import measure
from benchmarks.report import summarize
from benchmarks.scenarios import CASES
from codeguard.modules import unified_agent as agent
from codeguard.verification import evidence
from scripts.agent_demo import demo
from scripts.recovery_demo import fixture, SOURCE, TESTS


def refusal():
    """Prove that ambiguous input and refused testing cannot reach a worker."""
    with TemporaryDirectory() as tmp, patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE="sha256:"+"a"*64):
        root = Path(tmp).resolve() / "project"
        controller = fixture(root)
        with patch("codeguard.modules.testguard.execute", side_effect=PermissionError) as worker:
            invalid = agent.run(controller, "do fix addition and git status", confirm=lambda _: False)[1]
            declined = agent.run(controller, "do diagnose addition", confirm=lambda _: False)[1]
            return (invalid.status == "INVALID_INPUT" and declined.status == "CANCELLED"
                    and not worker.called and (root / "calc.py").read_bytes() == SOURCE.encode()
                    and (root / "test_calc.py").read_bytes() == TESTS.encode())


def workflow():
    # This helper checks Ask, four approvals, repaired bytes, protected tests,
    # APPLIED evidence, and rejection after restoring the production format.
    code = demo(False)
    return type(code) is int and code == 0


def suite():
    if len(CASES) != 20 or len({name for _, name in CASES}) != 20:
        raise ValueError
    with patch.object(evidence, "FORMAT", "offline.mvp.benchmark.v1"):
        return summarize([measure(case) for case in CASES])


def validate():
    states = dict(refusal="SKIPPED", workflow="SKIPPED", benchmarks="SKIPPED")
    report = dict(schema="codeguard.mvp.v1", mode="OFFLINE_SIMULATION", result="INCOMPLETE",
                  checks=states, benchmark=None, publication="BLOCKED", pinned_gitleaks="PENDING",
                  integrated_docker="PENDING", live_provider="PENDING", hosted_ci="UNCONFIRMED",
                  approvals="SIMULATED", transport="GUARDED")
    blocked = False

    def deny(*args, **kwargs):
        nonlocal blocked
        blocked = True
        raise PermissionError

    with ExitStack() as stack:
        sink = stack.enter_context(open(os.devnull, "w"))
        stack.enter_context(redirect_stdout(sink))
        stack.enter_context(redirect_stderr(sink))
        for target in ("socket.socket", "socket.create_connection", "socket.getaddrinfo",
                       "subprocess.Popen", "os.system", "codeguard.llm.provider.complete"):
            stack.enter_context(patch(target, deny))
        for name, check in (("refusal", refusal), ("workflow", workflow), ("benchmarks", suite)):
            try:
                value = check()
                if name == "benchmarks":
                    overall = value["overall"]
                    ok = overall["total"] == overall["passed"] == 20 and overall["failed"] == 0
                    report["benchmark"] = value
                else:
                    ok = value is True
                states[name] = "PASS" if ok else "FAIL"
            except Exception:
                states[name] = "ERROR"
            if blocked:
                report["transport"] = "ATTEMPT_BLOCKED"
                states[name] = "BLOCKED"
            if states[name] != "PASS":
                return report
    report["result"] = "OFFLINE_PASS"
    return report
