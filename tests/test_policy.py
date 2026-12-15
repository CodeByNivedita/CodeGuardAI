import hashlib
import json

from unittest.mock import Mock

import pytest

from codeguard.core.context import inspect_context

from codeguard.security.config import (
    compute_policy_hash,
    parse_policy_config,
)

from codeguard.security.policy import (
    INVALID_POLICY_HASH,
    PolicyEngine,
)

from codeguard.security.registry import (
    parse_supported_argv,
    resolve,
)


# Test fixtures

@pytest.fixture
def project_root(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / ".git").mkdir()

    return root.resolve()


@pytest.fixture
def context(project_root):
    return inspect_context(project_root)


@pytest.fixture
def git_executable(tmp_path):
    executable = tmp_path / "git.exe"

    executable.write_bytes(
        b"synthetic-git-executable-for-testing"
    )

    return executable.resolve()


@pytest.fixture
def config_data(project_root, git_executable):
    digest = hashlib.sha256(
        git_executable.read_bytes()
    ).hexdigest()

    return {
        "schema_version": 1,
        "policy_version": "1.0.0",
        "default_decision": "DENY",
        "allowed_operations": [
            "git_status",
            "current_branch",
        ],
        "trusted_roots": [
            str(project_root)
        ],
        "trusted_git_executable": str(git_executable),
        "trusted_git_sha256": digest,
        "permit_ttl_seconds": 30,
    }


@pytest.fixture
def config(config_data):
    return parse_policy_config(
        json.dumps(config_data)
    )


@pytest.fixture
def verifier():
    verifier = Mock()
    verifier.verify.return_value = True

    return verifier


@pytest.fixture
def engine(config, verifier):
    return PolicyEngine(
        config,
        repository_verifier=verifier,
    )


@pytest.fixture
def action(context):
    request = parse_supported_argv(
        ("git", "status"),
        "action_1",
    )

    return resolve(request, context)


# Authorized operations


def test_allow_git_status(
    engine,
    action,
    context,
):
    decision = engine.evaluate(action, context)

    assert decision.decision == "ALLOW"
    assert decision.rule_id == "CG-POL-ALLOW-001"


def test_allow_current_branch(engine, context):
    request = parse_supported_argv(
        ("git", "branch", "--show-current"),
        "action_2",
    )

    action = resolve(request, context)

    decision = engine.evaluate(action, context)

    assert decision.decision == "ALLOW"


def test_correct_policy_hash(
    engine,
    action,
    context,
    config,
):
    decision = engine.evaluate(action, context)

    assert decision.policy_hash == compute_policy_hash(
        config
    )


def test_verifier_receives_trusted_paths(
    engine,
    action,
    context,
    verifier,
    project_root,
    git_executable,
):
    engine.evaluate(action, context)

    verifier.verify.assert_called_once_with(
        project_root,
        git_executable,
    )


# Default-deny behaviour


def test_deny_missing_configuration(action, context):
    engine = PolicyEngine(None)

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-001"
    assert decision.policy_hash == INVALID_POLICY_HASH


def test_deny_dictionary_configuration(
    config_data,
    action,
    context,
):
    engine = PolicyEngine(config_data)

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-001"


@pytest.mark.parametrize(
    "changes",
    [
        {"default_decision": "ALLOW"},
        {"schema_version": 2},
        {"permit_ttl_seconds": 999},
        {"allowed_operations": ("git_push",)},
        {"trusted_roots": ("../outside",)},
        {"extra_field": True},
    ],
)
def test_deny_tampered_configuration(
    config,
    action,
    context,
    verifier,
    changes,
):
    tampered = config.model_copy(
        update=changes
    )

    engine = PolicyEngine(
        tampered,
        repository_verifier=verifier,
    )

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-001"

    verifier.verify.assert_not_called()


@pytest.mark.parametrize(
    "invalid_action",
    [
        None,
        {},
        "git status",
        123,
        True,
    ],
)
def test_deny_invalid_action(
    engine,
    context,
    verifier,
    invalid_action,
):
    decision = engine.evaluate(
        invalid_action,
        context,
    )

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-003"

    verifier.verify.assert_not_called()


@pytest.mark.parametrize(
    "invalid_context",
    [
        None,
        {},
        "project",
        123,
    ],
)
def test_deny_invalid_context(
    engine,
    action,
    verifier,
    invalid_context,
):
    decision = engine.evaluate(
        action,
        invalid_context,
    )

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-004"

    verifier.verify.assert_not_called()


# Operation restrictions


@pytest.mark.parametrize(
    "operation",
    [
        "git_push",
        "git_reset",
        "git_commit",
        "execute_shell",
        "unknown",
        "",
        None,
    ],
)
def test_deny_unknown_operation(
    engine,
    action,
    context,
    verifier,
    operation,
):
    tampered = action.model_copy(
        update={"operation": operation}
    )

    decision = engine.evaluate(
        tampered,
        context,
    )

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-005"

    verifier.verify.assert_not_called()


def test_deny_disabled_operation(
    config_data,
    action,
    context,
    verifier,
):
    config_data["allowed_operations"] = [
        "current_branch"
    ]

    config = parse_policy_config(
        json.dumps(config_data)
    )

    engine = PolicyEngine(
        config,
        repository_verifier=verifier,
    )

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-005"

    verifier.verify.assert_not_called()


def test_deny_empty_operation_list(
    config_data,
    action,
    context,
    verifier,
):
    config_data["allowed_operations"] = []

    config = parse_policy_config(
        json.dumps(config_data)
    )

    engine = PolicyEngine(
        config,
        repository_verifier=verifier,
    )

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-005"

    verifier.verify.assert_not_called()


# Trusted scope validation


def test_deny_empty_trusted_roots(
    config_data,
    action,
    context,
    verifier,
):
    config_data["trusted_roots"] = []

    config = parse_policy_config(
        json.dumps(config_data)
    )

    engine = PolicyEngine(
        config,
        repository_verifier=verifier,
    )

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-006"

    verifier.verify.assert_not_called()


def test_deny_untrusted_project(
    engine,
    tmp_path,
    verifier,
):
    other = tmp_path / "other_project"
    other.mkdir()
    (other / ".git").mkdir()

    context = inspect_context(other)

    request = parse_supported_argv(
        ("git", "status"),
        "action_2",
    )

    action = resolve(request, context)

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-007"

    verifier.verify.assert_not_called()


def test_deny_nested_project(
    engine,
    project_root,
    verifier,
):
    nested = project_root / "nested"
    nested.mkdir()
    (nested / ".git").mkdir()

    context = inspect_context(nested)

    request = parse_supported_argv(
        ("git", "status"),
        "nested_action",
    )

    action = resolve(request, context)

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-007"

    verifier.verify.assert_not_called()


def test_deny_changed_scope(
    engine,
    action,
    context,
    verifier,
):
    tampered = action.model_copy(
        update={"canonical_scope": "../outside"}
    )

    decision = engine.evaluate(
        tampered,
        context,
    )

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-007"

    verifier.verify.assert_not_called()


def test_deny_changed_project_identity(
    engine,
    action,
    context,
    verifier,
):
    tampered = context.model_copy(
        update={"project_id": "0" * 64}
    )

    decision = engine.evaluate(action, tampered)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-008"

    verifier.verify.assert_not_called()


def test_deny_removed_repository(
    engine,
    action,
    context,
    project_root,
    verifier,
):
    (project_root / ".git").rmdir()

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-008"

    verifier.verify.assert_not_called()


# Action integrity


@pytest.mark.parametrize(
    "changes",
    [
        {"arguments": ("push",)},
        {"arguments": ("status", "--short")},
        {"arguments": ("status", "--force")},
        {"arguments": ("status", "extra")},
        {"arguments": ()},
        {"arguments": ["status"]},
        {"adapter_id": "unknown"},
        {"action_digest": "0" * 64},
        {"action_id": "changed"},
        {"schema_version": 2},
        {"operation": "current_branch"},
        {"unexpected": True},
    ],
)
def test_deny_tampered_action(
    engine,
    action,
    context,
    verifier,
    changes,
):
    tampered = action.model_copy(
        update=changes
    )

    decision = engine.evaluate(
        tampered,
        context,
    )

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-008"

    verifier.verify.assert_not_called()


# Git executable integrity


def test_deny_missing_git_identity(
    config_data,
    action,
    context,
    verifier,
):
    config_data["trusted_git_executable"] = None
    config_data["trusted_git_sha256"] = None

    config = parse_policy_config(
        json.dumps(config_data)
    )

    engine = PolicyEngine(
        config,
        repository_verifier=verifier,
    )

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-010"

    verifier.verify.assert_not_called()


def test_deny_deleted_executable(
    engine,
    action,
    context,
    git_executable,
    verifier,
):
    git_executable.unlink()

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-011"

    verifier.verify.assert_not_called()


def test_deny_modified_executable(
    engine,
    action,
    context,
    git_executable,
    verifier,
):
    git_executable.write_bytes(
        b"modified-synthetic-content"
    )

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-011"

    verifier.verify.assert_not_called()


def test_deny_empty_executable(
    engine,
    action,
    context,
    git_executable,
    verifier,
):
    git_executable.write_bytes(b"")

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-011"

    verifier.verify.assert_not_called()


def test_deny_wrong_git_digest(
    config_data,
    action,
    context,
    verifier,
):
    config_data["trusted_git_sha256"] = "0" * 64

    config = parse_policy_config(
        json.dumps(config_data)
    )

    engine = PolicyEngine(
        config,
        repository_verifier=verifier,
    )

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-011"

    verifier.verify.assert_not_called()


def test_deny_project_controlled_git(
    config_data,
    project_root,
    action,
    context,
    verifier,
):
    executable = project_root / "git.exe"

    executable.write_bytes(
        b"synthetic-project-git"
    )

    config_data["trusted_git_executable"] = str(
        executable
    )

    config_data["trusted_git_sha256"] = (
        hashlib.sha256(
            executable.read_bytes()
        ).hexdigest()
    )

    config = parse_policy_config(
        json.dumps(config_data)
    )

    engine = PolicyEngine(
        config,
        repository_verifier=verifier,
    )

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-011"

    verifier.verify.assert_not_called()


def test_deny_directory_as_executable(
    engine,
    action,
    context,
    git_executable,
    verifier,
):
    git_executable.unlink()
    git_executable.mkdir()

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-011"

    verifier.verify.assert_not_called()


# Repository verifier


def test_deny_missing_repository_verifier(
    config,
    action,
    context,
):
    engine = PolicyEngine(config)

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-012"


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("Verification failed"),
        PermissionError("Access denied"),
        OSError("Read failure"),
        ValueError("Invalid repository"),
    ],
)
def test_deny_verifier_exception(
    engine,
    action,
    context,
    verifier,
    error,
):
    verifier.verify.side_effect = error

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-013"

    assert str(error) not in decision.explanation


@pytest.mark.parametrize(
    "result",
    [
        False,
        None,
        0,
        1,
        "True",
        "ALLOW",
        [],
        {},
    ],
)
def test_deny_invalid_verifier_result(
    engine,
    action,
    context,
    verifier,
    result,
):
    verifier.verify.return_value = result

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-014"


# Revalidation and fail-closed behaviour


def test_recheck_executable_on_every_decision(
    engine,
    action,
    context,
    git_executable,
):
    first = engine.evaluate(action, context)

    assert first.decision == "ALLOW"

    git_executable.write_bytes(
        b"changed-after-authorization"
    )

    second = engine.evaluate(action, context)

    assert second.decision == "DENY"
    assert second.rule_id == "CG-POL-011"


def test_recheck_repository_on_every_decision(
    engine,
    action,
    context,
    verifier,
):
    first = engine.evaluate(action, context)

    assert first.decision == "ALLOW"

    verifier.verify.return_value = False

    second = engine.evaluate(action, context)

    assert second.decision == "DENY"
    assert verifier.verify.call_count == 2


def test_deny_unexpected_internal_error(
    engine,
    action,
    context,
    monkeypatch,
):
    def unexpected_error(*args, **kwargs):
        raise RuntimeError(
            "synthetic-sensitive-error"
        )

    monkeypatch.setattr(
        "codeguard.security.policy.validate_resolved_action",
        unexpected_error,
    )

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-999"

    assert (
        "synthetic-sensitive-error"
        not in decision.explanation
    )


def test_denial_preserves_policy_hash(
    engine,
    action,
    context,
    config,
):
    tampered = action.model_copy(
        update={"action_digest": "0" * 64}
    )

    decision = engine.evaluate(tampered, context)

    assert decision.decision == "DENY"

    assert decision.policy_hash == compute_policy_hash(
        config
    )

# Executable identity security regression tests


def test_deny_hardlinked_executable(
    engine,
    action,
    context,
    git_executable,
    verifier,
    tmp_path,
):
    linked_file = tmp_path / "linked_git.exe"

    try:
        linked_file.hardlink_to(git_executable)

    except OSError as exc:
        pytest.skip(
            f"Hard links unavailable: {exc}"
        )

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-011"

    verifier.verify.assert_not_called()


@pytest.mark.parametrize(
    "field",
    [
        "st_dev",
        "st_ino",
        "st_size",
        "st_mtime_ns",
        "st_nlink",
    ],
)
@pytest.mark.parametrize("check_number", [1, 2])
def test_deny_changed_file_handle_metadata(
    engine,
    action,
    context,
    verifier,
    monkeypatch,
    field,
    check_number,
):
    import os

    from types import SimpleNamespace

    original_fstat = os.fstat
    calls = 0

    def modified_fstat(fd):
        nonlocal calls

        calls += 1

        metadata = original_fstat(fd)

        if calls != check_number:
            return metadata

        values = {
            "st_mode": metadata.st_mode,
            "st_dev": metadata.st_dev,
            "st_ino": metadata.st_ino,
            "st_size": metadata.st_size,
            "st_mtime_ns": metadata.st_mtime_ns,
            "st_nlink": metadata.st_nlink,
        }

        values[field] += 1

        return SimpleNamespace(**values)

    monkeypatch.setattr(
        "codeguard.security.policy.os",
        SimpleNamespace(fstat=modified_fstat),
    )

    decision = engine.evaluate(action, context)

    assert calls == check_number
    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-011"

    verifier.verify.assert_not_called()


def test_deny_file_handle_inspection_failure(
    engine,
    action,
    context,
    verifier,
    monkeypatch,
):
    from types import SimpleNamespace

    def failed_fstat(fd):
        raise OSError("Synthetic inspection failure")

    monkeypatch.setattr(
        "codeguard.security.policy.os",
        SimpleNamespace(fstat=failed_fstat),
    )

    decision = engine.evaluate(action, context)

    assert decision.decision == "DENY"
    assert decision.rule_id == "CG-POL-011"

    verifier.verify.assert_not_called()