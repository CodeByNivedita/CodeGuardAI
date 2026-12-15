import hashlib
import os

import pytest

from codeguard.core.context import inspect_context
from codeguard.schemas.actions import (
    CurrentBranchRequest,
    GitStatusRequest,
)
from codeguard.security.registry import (
    RegistryError,
    parse_supported_argv,
    resolve,
    validate_resolved_action,
)


@pytest.fixture
def project_root(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / ".git").mkdir()
    return root


@pytest.fixture
def context(project_root):
    return inspect_context(project_root)


@pytest.fixture
def status_request():
    return parse_supported_argv(
        ("git", "status"),
        "action_1",
    )


@pytest.fixture
def resolved_action(status_request, context):
    return resolve(status_request, context)


# Supported operations

def test_parse_git_status():
    request = parse_supported_argv(
        ("git", "status"),
        "action_1",
    )

    assert isinstance(request, GitStatusRequest)
    assert request.operation == "git_status"


def test_parse_current_branch():
    request = parse_supported_argv(
        ("git", "branch", "--show-current"),
        "action_2",
    )

    assert isinstance(request, CurrentBranchRequest)
    assert request.operation == "current_branch"


def test_list_arguments_supported():
    request = parse_supported_argv(
        ["git", "status"],
        "action_1",
    )

    assert request.operation == "git_status"


# Unsupported commands and arguments

@pytest.mark.parametrize(
    "argv",
    [
        (),
        ("git",),
        ("git", "push"),
        ("git", "push", "--force"),
        ("git", "reset", "--hard"),
        ("git", "status", "--short"),
        ("git", "status", "--help"),
        ("git", "branch"),
        ("git", "branch", "-D"),
        ("git", "log"),
        ("git", "checkout"),
        ("git", "commit"),
        ("python", "script.py"),
        ("cmd", "/c", "dir"),
        ("powershell", "Get-Process"),
        ("GIT", "status"),
        ("git", "STATUS"),
        ("git", " status"),
        ("git", "status "),
        ("git.exe", "status"),
        ("git", ""),
        ("git", None),
        ("git", 123),
        ("git", "x" * 129),
        ("git", "status", "extra", "argument"),
    ],
)
def test_reject_unsupported_commands(argv):
    with pytest.raises(RegistryError):
        parse_supported_argv(argv, "action_1")


@pytest.mark.parametrize(
    "argv",
    [
        ("git", "status; echo test"),
        ("git", "status && echo test"),
        ("git", "status | echo test"),
        ("git", "status\nanother"),
        ("git", "status\x00"),
        ("git", "$(echo test)"),
        ("git", "`echo test`"),
        ("git", "status", ">"),
    ],
)
def test_reject_shell_syntax(argv):
    with pytest.raises(RegistryError):
        parse_supported_argv(argv, "action_1")


@pytest.mark.parametrize(
    "argv",
    [
        "git status",
        None,
        123,
        {"command": "git status"},
    ],
)
def test_reject_invalid_argv_type(argv):
    with pytest.raises(RegistryError):
        parse_supported_argv(argv, "action_1")


@pytest.mark.parametrize(
    "action_id",
    [
        "",
        "invalid id",
        "../action",
        "action;test",
        "a" * 65,
        None,
        123,
    ],
)
def test_reject_invalid_action_id(action_id):
    with pytest.raises(RegistryError):
        parse_supported_argv(
            ("git", "status"),
            action_id,
        )


# Resolution

def test_resolve_git_status(
    status_request,
    context,
):
    action = resolve(status_request, context)

    assert action.operation == "git_status"
    assert action.adapter_id == "git_readonly"
    assert action.arguments == ("status",)
    assert action.canonical_scope == context.canonical_root
    assert len(action.action_digest) == 64


def test_resolve_current_branch(context):
    request = parse_supported_argv(
        ("git", "branch", "--show-current"),
        "action_2",
    )

    action = resolve(request, context)

    assert action.operation == "current_branch"
    assert action.arguments == (
        "branch",
        "--show-current",
    )


def test_digest_is_deterministic(
    status_request,
    context,
):
    first = resolve(status_request, context)
    second = resolve(status_request, context)

    assert first.action_digest == second.action_digest


def test_digest_changes_with_action_id(context):
    first = parse_supported_argv(
        ("git", "status"),
        "action_1",
    )

    second = parse_supported_argv(
        ("git", "status"),
        "action_2",
    )

    assert (
        resolve(first, context).action_digest
        != resolve(second, context).action_digest
    )


def test_digest_changes_with_operation(context):
    first = parse_supported_argv(
        ("git", "status"),
        "action_1",
    )

    second = parse_supported_argv(
        ("git", "branch", "--show-current"),
        "action_1",
    )

    assert (
        resolve(first, context).action_digest
        != resolve(second, context).action_digest
    )


def test_digest_changes_with_scope(
    tmp_path,
    context,
    status_request,
):
    other_root = tmp_path / "other"
    other_root.mkdir()
    (other_root / ".git").mkdir()

    other_context = inspect_context(other_root)

    first = resolve(status_request, context)
    second = resolve(status_request, other_context)

    assert first.action_digest != second.action_digest


# Request tampering

def test_reject_dictionary_request(context):
    with pytest.raises(RegistryError):
        resolve(
            {"operation": "git_status"},
            context,
        )


def test_reject_tampered_operation(
    status_request,
    context,
):
    tampered = status_request.model_copy(
        update={"operation": "git_push"}
    )

    with pytest.raises(RegistryError):
        resolve(tampered, context)


def test_reject_additional_parameters(
    status_request,
    context,
):
    parameters = status_request.parameters.model_copy(
        update={"extra": "--short"}
    )

    tampered = status_request.model_copy(
        update={"parameters": parameters}
    )

    with pytest.raises(RegistryError):
        resolve(tampered, context)


def test_reject_tampered_postcondition(
    status_request,
    context,
):
    postcondition = (
        status_request.expected_postcondition.model_copy(
            update={"kind": "current_branch"}
        )
    )

    tampered = status_request.model_copy(
        update={
            "expected_postcondition": postcondition
        }
    )

    with pytest.raises(RegistryError):
        resolve(tampered, context)


def test_reject_invalid_schema_version(
    status_request,
    context,
):
    tampered = status_request.model_copy(
        update={"schema_version": 2}
    )

    with pytest.raises(RegistryError):
        resolve(tampered, context)


# Context and scope validation

def test_reject_missing_repository(
    tmp_path,
    status_request,
):
    context = inspect_context(tmp_path)

    with pytest.raises(RegistryError):
        resolve(status_request, context)


def test_reject_removed_repository(
    project_root,
    context,
    status_request,
):
    (project_root / ".git").rmdir()

    with pytest.raises(RegistryError):
        resolve(status_request, context)


def test_reject_changed_project_id(
    context,
    status_request,
):
    tampered = context.model_copy(
        update={"project_id": "0" * 64}
    )

    with pytest.raises(RegistryError):
        resolve(status_request, tampered)


def test_reject_path_traversal(
    context,
    status_request,
):
    tampered = context.model_copy(
        update={
            "canonical_root": os.path.join(
                context.canonical_root,
                "..",
            )
        }
    )

    with pytest.raises(RegistryError):
        resolve(status_request, tampered)


def test_reject_invalid_context(status_request):
    with pytest.raises(RegistryError):
        resolve(status_request, None)


def test_reject_unsupported_git_context(
    context,
    status_request,
):
    git = context.git.model_copy(
        update={"repository_status": "unsupported"}
    )

    tampered = context.model_copy(
        update={"git": git}
    )

    with pytest.raises(RegistryError):
        resolve(status_request, tampered)


# Resolved action validation

def test_valid_resolved_action(
    resolved_action,
    context,
):
    assert (
        validate_resolved_action(
            resolved_action,
            context,
        )
        is None
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"operation": "git_push"},
        {"operation": "current_branch"},
        {"adapter_id": "unknown_adapter"},
        {"arguments": ("push",)},
        {"arguments": ("status", "--short")},
        {"arguments": ("status", "--force")},
        {"arguments": ("x" * 129,)},
        {"arguments": ["status"]},
        {"arguments": ()},
        {"action_digest": "0" * 64},
        {"action_id": "changed_action"},
        {"schema_version": 2},
        {"schema_version": True},
        {"canonical_scope": "invalid_scope"},
        {"unexpected_field": "value"},
    ],
)
def test_reject_tampered_resolved_action(
    resolved_action,
    context,
    changes,
):
    tampered = resolved_action.model_copy(
        update=changes
    )

    with pytest.raises(RegistryError):
        validate_resolved_action(
            tampered,
            context,
        )


def test_reject_cross_project_action(
    tmp_path,
    resolved_action,
):
    other_root = tmp_path / "other_project"
    other_root.mkdir()
    (other_root / ".git").mkdir()

    other_context = inspect_context(other_root)

    with pytest.raises(RegistryError):
        validate_resolved_action(
            resolved_action,
            other_context,
        )


def test_reject_forged_digest(
    resolved_action,
    context,
):
    forged_digest = hashlib.sha256(
        b"untrusted_action"
    ).hexdigest()

    tampered = resolved_action.model_copy(
        update={"action_digest": forged_digest}
    )

    with pytest.raises(RegistryError):
        validate_resolved_action(
            tampered,
            context,
        )