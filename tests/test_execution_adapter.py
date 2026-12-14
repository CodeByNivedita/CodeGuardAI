import hashlib

import pytest

from codeguard.core.context import inspect_context

from codeguard.execution.adapter import (
    AdapterError,
    build_git_argv,
)

from codeguard.security.config import SafetyConfig

from codeguard.security.registry import (
    parse_supported_argv,
    resolve,
)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()

    (root / ".git").mkdir()

    return root.resolve()


@pytest.fixture
def context(project):
    return inspect_context(project)


@pytest.fixture
def config(tmp_path, project):
    executable = tmp_path / "git.exe"

    content = b"synthetic-git-executable"
    executable.write_bytes(content)

    return SafetyConfig(
        schema_version=1,
        policy_version="1.0.0",
        default_decision="DENY",
        allowed_operations=(
            "git_status",
            "current_branch",
        ),
        trusted_roots=(str(project),),
        trusted_git_executable=str(executable.resolve()),
        trusted_git_sha256=hashlib.sha256(
            content
        ).hexdigest(),
        permit_ttl_seconds=30,
    )


@pytest.fixture
def status_action(context):
    request = parse_supported_argv(
        ("git", "status"),
        "status_001",
    )

    return resolve(request, context)


@pytest.fixture
def branch_action(context):
    request = parse_supported_argv(
        ("git", "branch", "--show-current"),
        "branch_001",
    )

    return resolve(request, context)


def test_git_status_arguments(
    status_action,
    context,
    config,
):
    result = build_git_argv(
        status_action,
        context,
        config,
    )

    assert result == (
        config.trusted_git_executable,
        "status",
    )


def test_current_branch_arguments(
    branch_action,
    context,
    config,
):
    result = build_git_argv(
        branch_action,
        context,
        config,
    )

    assert result == (
        config.trusted_git_executable,
        "branch",
        "--show-current",
    )


def test_arguments_are_tuple(
    status_action,
    context,
    config,
):
    result = build_git_argv(
        status_action,
        context,
        config,
    )

    assert type(result) is tuple
    assert all(type(arg) is str for arg in result)


@pytest.mark.parametrize(
    "arguments",
    [
        (),
        ("status", "--short"),
        ("status", "--ignored"),
        ("branch",),
        ("branch", "--all"),
        ("log",),
        ("diff",),
        ("version",),
        ("status", ""),
        ("STATUS",),
        ("status ",),
        ("status\n",),
        ("status\x00",),
        ["status"],
        "status",
        None,
    ],
)
def test_tampered_arguments(
    status_action,
    context,
    config,
    arguments,
):
    modified = status_action.model_copy(
        update={"arguments": arguments}
    )

    with pytest.raises(AdapterError):
        build_git_argv(modified, context, config)


@pytest.mark.parametrize(
    "operation",
    [
        "unknown",
        "git_log",
        "git_diff",
        "git_branch",
        "current_branch",
        "",
        None,
        123,
    ],
)
def test_tampered_operation(
    status_action,
    context,
    config,
    operation,
):
    modified = status_action.model_copy(
        update={"operation": operation}
    )

    with pytest.raises(AdapterError):
        build_git_argv(modified, context, config)


@pytest.mark.parametrize(
    "adapter_id",
    [
        "unknown",
        "shell",
        "git",
        "",
        None,
        123,
    ],
)
def test_untrusted_adapter(
    status_action,
    context,
    config,
    adapter_id,
):
    modified = status_action.model_copy(
        update={"adapter_id": adapter_id}
    )

    with pytest.raises(AdapterError):
        build_git_argv(modified, context, config)


def test_tampered_digest(
    status_action,
    context,
    config,
):
    modified = status_action.model_copy(
        update={"action_digest": "0" * 64}
    )

    with pytest.raises(AdapterError):
        build_git_argv(modified, context, config)


def test_tampered_action_id(
    status_action,
    context,
    config,
):
    modified = status_action.model_copy(
        update={"action_id": "different_action"}
    )

    with pytest.raises(AdapterError):
        build_git_argv(modified, context, config)


def test_untrusted_root(
    status_action,
    context,
    config,
):
    modified_config = config.model_copy(
        update={"trusted_roots": ()}
    )

    with pytest.raises(AdapterError):
        build_git_argv(
            status_action,
            context,
            modified_config,
        )


def test_operation_disabled(
    status_action,
    context,
    config,
):
    modified_config = config.model_copy(
        update={
            "allowed_operations": ("current_branch",)
        }
    )

    with pytest.raises(AdapterError):
        build_git_argv(
            status_action,
            context,
            modified_config,
        )


def test_missing_git_identity(
    status_action,
    context,
    config,
):
    modified_config = config.model_copy(
        update={
            "trusted_git_executable": None,
            "trusted_git_sha256": None,
        }
    )

    with pytest.raises(AdapterError):
        build_git_argv(
            status_action,
            context,
            modified_config,
        )


def test_relative_executable(
    status_action,
    context,
    config,
):
    modified_config = config.model_copy(
        update={"trusted_git_executable": "git.exe"}
    )

    with pytest.raises(AdapterError):
        build_git_argv(
            status_action,
            context,
            modified_config,
        )


def test_repository_removed(
    status_action,
    context,
    config,
    project,
):
    (project / ".git").rmdir()

    with pytest.raises(AdapterError):
        build_git_argv(
            status_action,
            context,
            config,
        )


def test_context_identity_changed(
    status_action,
    context,
    config,
):
    modified_context = context.model_copy(
        update={"project_id": "0" * 64}
    )

    with pytest.raises(AdapterError):
        build_git_argv(
            status_action,
            modified_context,
            config,
        )


@pytest.mark.parametrize(
    "invalid",
    [None, True, 123, "invalid", {}, []],
)
def test_invalid_action_type(
    invalid,
    context,
    config,
):
    with pytest.raises(AdapterError):
        build_git_argv(invalid, context, config)


@pytest.mark.parametrize(
    "invalid",
    [None, True, 123, "invalid", {}, []],
)
def test_invalid_config_type(
    invalid,
    status_action,
    context,
):
    with pytest.raises(AdapterError):
        build_git_argv(status_action, context, invalid)


def test_path_environment_independence(
    monkeypatch,
    status_action,
    context,
    config,
):
    monkeypatch.setenv("PATH", "")

    result = build_git_argv(
        status_action,
        context,
        config,
    )

    assert result[0] == config.trusted_git_executable