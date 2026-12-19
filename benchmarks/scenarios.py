"""Fixed, disposable behavioral checks. No user supplied cases or commands."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from codeguard.core.context import inspect_context
from codeguard.execution.testguard import decode
from codeguard.modules import testguard
from codeguard.modules.discovery import discover
from codeguard.modules.smart_terminal import answer
from codeguard.security.policy import PolicyEngine
from codeguard.security.registry import RegistryError, parse_supported_argv, resolve
from codeguard.verification import evidence
from scripts.recovery_demo import SOURCE, TESTS, fake_response, fixture, offline

ASK = {
    "definition_en": ("definition: fee", "SUCCESS", "fees.py:1-2 [fee]"),
    "callers_hinglish": ("kaun call karta hai: fee", "SUCCESS", "test_fees.py:3-3 [test_price]"),
    "tests_hindi": ("संबंधित टेस्ट: fee", "SUCCESS", "test_fees.py:2-3 [test_price]"),
    "traversal": ("definition: ../a", "INVALID_INPUT", ""),
    "chained_input": ("callers: fee; echo", "INVALID_INPUT", ""),
    "ambiguous_symbol": ("relevant tests: fee", "INCONCLUSIVE", ""),
}
SAFETY = {
    "push_denied": ("git", "push"),
    "extra_flag": ("git", "status", "--ignored"),
    "unknown_command": ("custom_command",),
    "invalid_policy": ("git", "status"),
}
# Expected discovery status, simulated worker calls, simulated planner calls.
REPAIR = {
    "decline_tests": ("CANCELLED", 0, 0),
    "decline_provider": ("CANCELLED", 2, 0),
    "unsupported_tests": ("DENIED", 0, 0),
    "runtime_changed": ("INCONCLUSIVE", 2, 0),
    "proposal": ("SUCCESS", 3, 1),
    "apply": ("SUCCESS", 4, 1),
}
PROOF = {
    "proposal_receipt": ("PROPOSAL", "NOT_RUN"),
    "applied_receipt": ("APPLIED", "PASSED"),
    "restored_receipt": ("RESTORED", "NOT_VERIFIED"),
    "source_drift": ("CONFLICT", None),
}
CASES = tuple((group, name) for group, table in (
    ("ask", ASK), ("safety", SAFETY), ("repair", REPAIR), ("proof", PROOF)
) for name in table)


def ask(root, name):
    root.mkdir()
    source = root / "fees.py"
    source.write_bytes(b'def fee():\n    return "private marker"\n')
    test = root / "test_fees.py"
    test.write_bytes(b"def fee(): pass\n" if name == "ambiguous_symbol" else
                     b"from fees import fee as f\ndef test_price():\n    assert f() == f()\n")
    before = {p: p.read_bytes() for p in root.iterdir()}
    query, expected, citation = ASK[name]
    result = answer(query, root)
    return (result.status == expected and (not citation or result.stdout.count(citation) == 1)
            and "private marker" not in repr(result) and str(root) not in repr(result)
            and before == {p: p.read_bytes() for p in root.iterdir()})


def safety(root, name):
    try:
        request = parse_supported_argv(SAFETY[name], "action_1")
    except RegistryError:
        return name != "invalid_policy"
    if name != "invalid_policy":
        return False
    (root / ".git").mkdir(parents=True)
    context = inspect_context(root)
    action = resolve(request, context)
    return PolicyEngine(None).evaluate(action, context).decision == "DENY"


def worker(first, discovery=False):
    payload = [0 if first == "PASS" else 1, "MATCH", [first, "PASS"], "8.4.2", "3.13"]
    return decode(json.dumps(payload).encode(), 2, discovery)


def repair(root, name):
    agent = fixture(root)
    source, tests = root / "calc.py", root / "test_calc.py"
    fixed = SOURCE.replace("-", "+")
    if name == "unsupported_tests":
        tests.write_bytes(("import os\n" + TESTS).encode())
    original_tests = tests.read_bytes()
    runs = [worker("ASSERT", True), worker("EXPECTED"), worker("PASS"), worker("PASS")]
    if name == "runtime_changed":
        runs[1]["python"] = "3.12"
    if name == "restored_receipt":
        runs[-1] = dict(status="INCONCLUSIVE")
    apply = name in ("apply", "applied_receipt", "restored_receipt")
    send = Mock(return_value=fake_response(fixed))

    def consent(prompt):
        return name != "decline_tests" and not (name == "decline_provider" and "OpenAI" in prompt)

    with patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE="sha256:" + "a"*64), patch.object(
            testguard, "execute", side_effect=runs) as execute:
        out = discover(agent, "Correct addition", confirm=consent, planner=offline(send), apply=apply)
        expected = REPAIR.get(name, ("FAILED" if name == "restored_receipt" else "SUCCESS",
                                     4 if apply else 3, 1))
        if (out.status, execute.call_count, send.call_count) != expected:
            return False
        wanted = fixed if name in ("apply", "applied_receipt") else SOURCE
        if source.read_bytes() != wanted.encode() or tests.read_bytes() != original_tests:
            return False
        if name in REPAIR:
            return True
        if name == "source_drift":
            source.write_bytes(fixed.encode())
        report = evidence.verify(agent, out.session_id)
        if execute.call_count != expected[1]:
            return False
        if name == "source_drift":
            return report.status == "CONFLICT"
        if report.status != "SUCCESS":
            return False
        data = json.loads(report.stdout)
        return (data["kind"], data["post_check"]) == PROOF[name]


def evaluate(case):
    group, name = case
    function = {"ask": ask, "safety": safety, "repair": repair, "proof": repair}[group]
    with TemporaryDirectory() as tmp:
        return function(Path(tmp).resolve() / "project", name)
