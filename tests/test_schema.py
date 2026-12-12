import pytest
from pydantic import TypeAdapter, ValidationError

from codeguard.schemas.actions import (
    ActionRequest,
    ResolvedAction,
)
from codeguard.schemas.results import (
    PolicyDecision,
    ExecutionPermit,
    ExecutionResult,
    SessionStatus,
)


adapter = TypeAdapter(ActionRequest)


# ActionRequest tests

@pytest.mark.parametrize("operation", [
    "git_status",
    "current_branch",
])
def test_valid_action(operation):
    action = adapter.validate_python({
        "action_id": "a1",
        "operation": operation,
        "parameters": {},
    })

    assert action.operation == operation
    assert action.schema_version == 1
    assert action.expected_postcondition.kind == operation


@pytest.mark.parametrize("operation", [
    "force_push",
    "delete_project",
    "unknown",
])
def test_unknown_action(operation):
    with pytest.raises(ValidationError):
        adapter.validate_python({
            "action_id": "a1",
            "operation": operation,
            "parameters": {},
        })


def test_extra_parameters():
    with pytest.raises(ValidationError):
        adapter.validate_python({
            "action_id": "a1",
            "operation": "git_status",
            "parameters": {"force": True},
        })


def test_fake_approval():
    with pytest.raises(ValidationError):
        adapter.validate_python({
            "action_id": "a1",
            "operation": "git_status",
            "parameters": {},
            "approved": True,
        })


def test_invalid_action_id():
    with pytest.raises(ValidationError):
        adapter.validate_python({
            "action_id": "../invalid",
            "operation": "git_status",
            "parameters": {},
        })


def test_invalid_schema_version():
    with pytest.raises(ValidationError):
        adapter.validate_python({
            "schema_version": 2,
            "action_id": "a1",
            "operation": "git_status",
            "parameters": {},
        })


def test_wrong_postcondition():
    with pytest.raises(ValidationError):
        adapter.validate_python({
            "action_id": "a1",
            "operation": "git_status",
            "parameters": {},
            "expected_postcondition": {
                "kind": "current_branch"
            },
        })


def test_immutable_action():
    action = adapter.validate_python({
        "action_id": "a1",
        "operation": "git_status",
        "parameters": {},
    })

    with pytest.raises(ValidationError):
        action.action_id = "a2"


# ResolvedAction tests

def test_valid_resolved_action():
    action = ResolvedAction(
        action_id="a1",
        operation="git_status",
        adapter_id="git",
        arguments=("status",),
        canonical_scope="C:/projects/demo",
        action_digest="a" * 64,
    )

    assert action.arguments == ("status",)


def test_invalid_action_digest():
    with pytest.raises(ValidationError):
        ResolvedAction(
            action_id="a1",
            operation="git_status",
            adapter_id="git",
            arguments=("status",),
            canonical_scope="C:/projects/demo",
            action_digest="invalid",
        )


# PolicyDecision tests

@pytest.mark.parametrize("decision", [
    "ALLOW",
    "DENY",
    "REQUIRE_APPROVAL",
])
def test_valid_policy_decision(decision):
    result = PolicyDecision(
        decision=decision,
        rule_id="CG-01",
        explanation="Test decision",
        policy_hash="a" * 64,
    )

    assert result.decision == decision


def test_invalid_policy_decision():
    with pytest.raises(ValidationError):
        PolicyDecision(
            decision="BYPASS",
            rule_id="CG-01",
            explanation="Invalid decision",
            policy_hash="a" * 64,
        )


# ExecutionPermit tests

def test_valid_permit():
    permit = ExecutionPermit(
        action_digest="a" * 64,
        canonical_scope="C:/projects/demo",
        policy_hash="b" * 64,
        expires_at=2000000000,
        nonce="c" * 64,
    )

    assert permit.snapshot_hash is None


def test_invalid_permit_expiry():
    with pytest.raises(ValidationError):
        ExecutionPermit(
            action_digest="a" * 64,
            canonical_scope="C:/projects/demo",
            policy_hash="b" * 64,
            expires_at=-1,
            nonce="c" * 64,
        )


# ExecutionResult tests

def test_successful_execution():
    result = ExecutionResult(
        action_id="a1",
        exit_code=0,
        duration_ms=100,
        status="SUCCESS",
    )

    assert result.status == "SUCCESS"


def test_false_success():
    with pytest.raises(ValidationError):
        ExecutionResult(
            action_id="a1",
            exit_code=1,
            duration_ms=100,
            status="SUCCESS",
        )


def test_valid_timeout():
    result = ExecutionResult(
        action_id="a1",
        duration_ms=100,
        timed_out=True,
        status="TIMEOUT",
    )

    assert result.timed_out is True


def test_invalid_timeout():
    with pytest.raises(ValidationError):
        ExecutionResult(
            action_id="a1",
            duration_ms=100,
            timed_out=False,
            status="TIMEOUT",
        )


def test_negative_duration():
    with pytest.raises(ValidationError):
        ExecutionResult(
            action_id="a1",
            duration_ms=-100,
            status="FAILED",
        )


def test_oversized_output():
    with pytest.raises(ValidationError):
        ExecutionResult(
            action_id="a1",
            duration_ms=100,
            stdout="a" * 65537,
            status="FAILED",
        )


def test_strict_data_type():
    with pytest.raises(ValidationError):
        ExecutionResult(
            action_id="a1",
            exit_code="0",
            duration_ms=100,
            status="SUCCESS",
        )


# SessionStatus tests

def test_valid_session_status():
    assert (
        TypeAdapter(SessionStatus).validate_python("VERIFIED")
        == "VERIFIED"
    )


def test_invalid_session_status():
    with pytest.raises(ValidationError):
        TypeAdapter(SessionStatus).validate_python("UNKNOWN")