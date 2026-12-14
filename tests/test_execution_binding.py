import hashlib

import pytest

from codeguard.core.context import inspect_context

from codeguard.execution.binding import (
    BindingError,
    verify_dispatch_binding,
)

from codeguard.security.config import SafetyConfig
from codeguard.security.permits import (
    PermitError,
    PermitService,
)

from codeguard.security.registry import (
    parse_supported_argv,
    resolve,
)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()

    git_directory = root / ".git"
    git_directory.mkdir()

    (git_directory / "config").write_text(
        "[core]\n"
        "repositoryformatversion = 0\n"
        "bare = false\n",
        encoding="ascii",
    )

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
def action(context):
    request = parse_supported_argv(
        ("git", "status"),
        "binding_test_001",
    )

    return resolve(request, context)


@pytest.fixture
def service(config):
    return PermitService(config)


@pytest.fixture
def permit(service, action, context):
    return service.issue_permit(action, context)


def test_valid_binding(action, context, permit, config):
    result = verify_dispatch_binding(
        action,
        context,
        permit,
        config,
    )

    assert result is None


def test_valid_branch_binding(context, service, config):
    request = parse_supported_argv(
        ("git", "branch", "--show-current"),
        "branch_test_001",
    )

    action = resolve(request, context)
    permit = service.issue_permit(action, context)

    assert verify_dispatch_binding(
        action,
        context,
        permit,
        config,
    ) is None


def test_binding_does_not_consume_permit(
    action,
    context,
    permit,
    config,
    service,
):
    verify_dispatch_binding(
        action,
        context,
        permit,
        config,
    )

    service.consume_permit(
        permit,
        action,
        context,
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            context,
        )


def test_changed_policy_hash(
    action,
    context,
    permit,
    config,
):
    modified = permit.model_copy(
        update={"policy_hash": "0" * 64}
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, modified, config
        )


def test_changed_action_digest(
    action,
    context,
    permit,
    config,
):
    modified = permit.model_copy(
        update={"action_digest": "0" * 64}
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, modified, config
        )


def test_changed_permit_scope(
    action,
    context,
    permit,
    config,
    tmp_path,
):
    modified = permit.model_copy(
        update={"canonical_scope": str(tmp_path)}
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, modified, config
        )


def test_snapshot_permit_rejected(
    action,
    context,
    permit,
    config,
):
    modified = permit.model_copy(
        update={"snapshot_hash": "a" * 64}
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, modified, config
        )


def test_changed_config_ttl(
    action,
    context,
    permit,
    config,
):
    modified = config.model_copy(
        update={"permit_ttl_seconds": 45}
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, permit, modified
        )


def test_changed_executable_hash(
    action,
    context,
    permit,
    config,
):
    modified = config.model_copy(
        update={"trusted_git_sha256": "f" * 64}
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, permit, modified
        )


def test_missing_git_identity(
    action,
    context,
    permit,
    config,
):
    modified = config.model_copy(
        update={
            "trusted_git_executable": None,
            "trusted_git_sha256": None,
        }
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, permit, modified
        )


def test_removed_trusted_roots(
    action,
    context,
    permit,
    config,
):
    modified = config.model_copy(
        update={"trusted_roots": ()}
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, permit, modified
        )


def test_disabled_operation(
    action,
    context,
    permit,
    config,
):
    modified = config.model_copy(
        update={
            "allowed_operations": ("current_branch",)
        }
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, permit, modified
        )


def test_changed_context_identity(
    action,
    context,
    permit,
    config,
):
    modified = context.model_copy(
        update={"project_id": "0" * 64}
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, modified, permit, config
        )


def test_changed_action_id(
    action,
    context,
    permit,
    config,
):
    modified = action.model_copy(
        update={"action_id": "different_action"}
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            modified, context, permit, config
        )


def test_different_valid_action(
    context,
    permit,
    config,
):
    request = parse_supported_argv(
        ("git", "branch", "--show-current"),
        "different_action",
    )

    different_action = resolve(request, context)

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            different_action,
            context,
            permit,
            config,
        )


@pytest.mark.parametrize(
    "version",
    [0, 2, True, False, "1", None],
)
def test_invalid_permit_version(
    action,
    context,
    permit,
    config,
    version,
):
    modified = permit.model_copy(
        update={"schema_version": version}
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, modified, config
        )


@pytest.mark.parametrize(
    "invalid",
    [None, True, 123, "permit", {}, []],
)
def test_invalid_permit_type(
    action,
    context,
    config,
    invalid,
):
    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, invalid, config
        )


@pytest.mark.parametrize(
    "invalid",
    [None, True, 123, "action", {}, []],
)
def test_invalid_action_type(
    context,
    permit,
    config,
    invalid,
):
    with pytest.raises(BindingError):
        verify_dispatch_binding(
            invalid, context, permit, config
        )


@pytest.mark.parametrize(
    "invalid",
    [None, True, 123, "config", {}, []],
)
def test_invalid_config_type(
    action,
    context,
    permit,
    invalid,
):
    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, permit, invalid
        )


def test_extra_permit_field(
    action,
    context,
    permit,
    config,
):
    modified = permit.model_copy(
        update={"unexpected_field": True}
    )

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, modified, config
        )


def test_repository_removed(
    action,
    context,
    permit,
    config,
    project,
):
    git_directory = project / ".git"

    (git_directory / "config").unlink()
    git_directory.rmdir()

    with pytest.raises(BindingError):
        verify_dispatch_binding(
            action, context, permit, config
        )