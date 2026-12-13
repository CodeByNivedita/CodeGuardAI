import hashlib
import json
import threading

from concurrent.futures import ThreadPoolExecutor

import pytest

from codeguard.core.context import inspect_context

from codeguard.schemas.results import ExecutionPermit

from codeguard.security.config import (
    compute_policy_hash,
    parse_policy_config,
)

from codeguard.security.permits import (
    PermitError,
    PermitService,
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

    git = root / ".git"
    git.mkdir()

    (git / "config").write_text(
        "[core]\n"
        "repositoryformatversion = 0\n"
        "bare = false\n",
        encoding="ascii",
    )

    return root.resolve()


@pytest.fixture
def git_executable(tmp_path):
    executable = tmp_path / "git.exe"

    executable.write_bytes(
        b"synthetic-git-executable"
    )

    return executable.resolve()


@pytest.fixture
def config_data(project_root, git_executable):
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
        "trusted_git_sha256": hashlib.sha256(
            git_executable.read_bytes()
        ).hexdigest(),
        "permit_ttl_seconds": 30,
    }


@pytest.fixture
def config(config_data):
    return parse_policy_config(
        json.dumps(config_data)
    )


@pytest.fixture
def service(config):
    return PermitService(config)


@pytest.fixture
def context(project_root):
    return inspect_context(project_root)


@pytest.fixture
def action(context):
    request = parse_supported_argv(
        ("git", "status"),
        "action_1",
    )

    return resolve(request, context)


@pytest.fixture
def permit(service, action, context):
    return service.issue_permit(
        action,
        context,
    )


# Permit issuance


def test_issue_valid_permit(permit):
    assert isinstance(permit, ExecutionPermit)


def test_action_digest_binding(permit, action):
    assert permit.action_digest == action.action_digest


def test_scope_binding(permit, context):
    assert permit.canonical_scope == context.canonical_root


def test_policy_binding(permit, config):
    assert permit.policy_hash == compute_policy_hash(
        config
    )


def test_snapshot_not_enabled(permit):
    assert permit.snapshot_hash is None


def test_nonce_format(permit):
    assert len(permit.nonce) == 64

    assert all(
        character in "0123456789abcdef"
        for character in permit.nonce
    )


def test_unique_nonces(service, action, context):
    nonces = {
        service.issue_permit(action, context).nonce
        for _ in range(20)
    }

    assert len(nonces) == 20


def test_current_branch_permit(service, context):
    request = parse_supported_argv(
        ("git", "branch", "--show-current"),
        "action_2",
    )

    action = resolve(request, context)

    permit = service.issue_permit(action, context)

    assert permit.action_digest == action.action_digest


# Successful consumption


def test_consume_valid_permit(
    service,
    permit,
    action,
    context,
):
    result = service.consume_permit(
        permit,
        action,
        context,
    )

    assert result is None


def test_multiple_independent_permits(
    service,
    action,
    context,
):
    first = service.issue_permit(action, context)
    second = service.issue_permit(action, context)

    service.consume_permit(first, action, context)
    service.consume_permit(second, action, context)


# Replay prevention


def test_reject_replayed_permit(
    service,
    permit,
    action,
    context,
):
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


def test_reject_copied_permit_after_consumption(
    service,
    permit,
    action,
    context,
):
    copied = permit.model_copy()

    service.consume_permit(
        permit,
        action,
        context,
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            copied,
            action,
            context,
        )


def test_reject_permit_from_another_service(
    config,
    permit,
    action,
    context,
):
    other_service = PermitService(config)

    with pytest.raises(PermitError):
        other_service.consume_permit(
            permit,
            action,
            context,
        )


def test_reject_unknown_nonce(
    service,
    permit,
    action,
    context,
):
    forged = permit.model_copy(
        update={"nonce": "0" * 64}
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            forged,
            action,
            context,
        )


# Permit tampering


@pytest.mark.parametrize(
    "changes",
    [
        {"action_digest": "0" * 64},
        {"policy_hash": "0" * 64},
        {"canonical_scope": "../outside"},
        {"expires_at": 9999999999},
        {"expires_at": 0},
        {"expires_at": -1},
        {"expires_at": True},
        {"expires_at": "123"},
        {"nonce": "invalid"},
        {"nonce": ""},
        {"nonce": None},
        {"nonce": "A" * 64},
        {"schema_version": 2},
        {"schema_version": True},
        {"snapshot_hash": "a" * 64},
        {"unexpected_field": True},
        {"action_digest": None},
        {"policy_hash": None},
        {"canonical_scope": None},
    ],
)
def test_reject_tampered_permit(
    service,
    permit,
    action,
    context,
    changes,
):
    tampered = permit.model_copy(
        update=changes
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            tampered,
            action,
            context,
        )


@pytest.mark.parametrize(
    "invalid_permit",
    [
        None,
        True,
        123,
        {},
        "approved",
        [],
    ],
)
def test_reject_invalid_permit_type(
    service,
    action,
    context,
    invalid_permit,
):
    with pytest.raises(PermitError):
        service.consume_permit(
            invalid_permit,
            action,
            context,
        )


def test_reject_fabricated_permit(
    service,
    action,
    context,
    config,
):
    fabricated = ExecutionPermit(
        action_digest=action.action_digest,
        canonical_scope=action.canonical_scope,
        policy_hash=compute_policy_hash(config),
        snapshot_hash=None,
        expires_at=9999999999,
        nonce="f" * 64,
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            fabricated,
            action,
            context,
        )


# Action binding


def test_reject_different_operation(
    service,
    permit,
    context,
):
    request = parse_supported_argv(
        ("git", "branch", "--show-current"),
        "action_1",
    )

    different_action = resolve(request, context)

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            different_action,
            context,
        )


def test_reject_different_action_id(
    service,
    permit,
    context,
):
    request = parse_supported_argv(
        ("git", "status"),
        "different_action",
    )

    different_action = resolve(request, context)

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            different_action,
            context,
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"arguments": ("push",)},
        {"arguments": ("status", "--short")},
        {"arguments": ()},
        {"operation": "git_push"},
        {"adapter_id": "unknown"},
        {"action_digest": "0" * 64},
        {"canonical_scope": "../outside"},
        {"schema_version": 2},
        {"action_id": "modified"},
    ],
)
def test_reject_tampered_action_during_consumption(
    service,
    permit,
    action,
    context,
    changes,
):
    tampered = action.model_copy(
        update=changes
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            tampered,
            context,
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"operation": "git_push"},
        {"arguments": ("push",)},
        {"action_digest": "0" * 64},
        {"adapter_id": "unknown"},
        {"canonical_scope": "../outside"},
    ],
)
def test_reject_unauthorized_issuance(
    service,
    action,
    context,
    changes,
):
    tampered = action.model_copy(
        update=changes
    )

    with pytest.raises(PermitError):
        service.issue_permit(
            tampered,
            context,
        )


# Expiration checks


def test_permit_expiration_timestamp(
    service,
    action,
    context,
    monkeypatch,
):
    monkeypatch.setattr(
        "codeguard.security.permits.time.time",
        lambda: 1000,
    )

    permit = service.issue_permit(action, context)

    assert permit.expires_at == 1030


def test_reject_expired_permit(
    service,
    permit,
    action,
    context,
    monkeypatch,
):
    monkeypatch.setattr(
        "codeguard.security.permits.time.time",
        lambda: permit.expires_at + 1,
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            context,
        )


def test_reject_exact_expiration_boundary(
    service,
    permit,
    action,
    context,
    monkeypatch,
):
    monkeypatch.setattr(
        "codeguard.security.permits.time.time",
        lambda: permit.expires_at,
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            context,
        )


def test_monotonic_expiration(
    service,
    action,
    context,
    monkeypatch,
):
    clock = [100.0]

    monkeypatch.setattr(
        "codeguard.security.permits.time.monotonic",
        lambda: clock[0],
    )

    permit = service.issue_permit(action, context)

    clock[0] += 31

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            context,
        )


def test_wall_clock_rollback_cannot_extend_permit(
    service,
    action,
    context,
    monkeypatch,
):
    wall = [1000.0]
    monotonic = [100.0]

    monkeypatch.setattr(
        "codeguard.security.permits.time.time",
        lambda: wall[0],
    )

    monkeypatch.setattr(
        "codeguard.security.permits.time.monotonic",
        lambda: monotonic[0],
    )

    permit = service.issue_permit(action, context)

    wall[0] -= 500
    monotonic[0] += 31

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            context,
        )


# Fresh authorization


def test_reject_changed_git_executable(
    service,
    permit,
    action,
    context,
    git_executable,
):
    git_executable.write_bytes(
        b"changed-executable"
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            context,
        )


def test_reject_removed_git_executable(
    service,
    permit,
    action,
    context,
    git_executable,
):
    git_executable.unlink()

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            context,
        )


def test_reject_changed_repository_config(
    service,
    permit,
    action,
    context,
    project_root,
):
    config_path = project_root / ".git" / "config"

    config_path.write_text(
        "[unsupported]\n",
        encoding="ascii",
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            context,
        )


def test_reject_removed_repository(
    service,
    permit,
    action,
    context,
    project_root,
):
    git = project_root / ".git"

    (git / "config").unlink()
    git.rmdir()

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            context,
        )


def test_reject_changed_context(
    service,
    permit,
    action,
    context,
):
    changed = context.model_copy(
        update={"project_id": "0" * 64}
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            changed,
        )


def test_reject_changed_policy(
    service,
    permit,
    action,
    context,
    config,
    monkeypatch,
):
    changed = config.model_copy(
        update={"permit_ttl_seconds": 10}
    )

    monkeypatch.setattr(
        service,
        "_config",
        changed,
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            context,
        )


def test_reject_cross_project_context(
    service,
    permit,
    action,
    tmp_path,
):
    other = tmp_path / "other_project"
    other.mkdir()

    (other / ".git").mkdir()

    other_context = inspect_context(other)

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            other_context,
        )


# Permit revocation


def test_revoke_all_permits(
    service,
    action,
    context,
):
    permits = [
        service.issue_permit(action, context)
        for _ in range(5)
    ]

    service.revoke_all()

    for permit in permits:
        with pytest.raises(PermitError):
            service.consume_permit(
                permit,
                action,
                context,
            )


def test_issue_after_revocation(
    service,
    action,
    context,
):
    service.issue_permit(action, context)

    service.revoke_all()

    new_permit = service.issue_permit(
        action,
        context,
    )

    service.consume_permit(
        new_permit,
        action,
        context,
    )


def test_revoke_empty_store(service):
    service.revoke_all()
    service.revoke_all()


# Resource limits


def test_active_permit_limit(
    service,
    action,
    context,
    monkeypatch,
):
    monkeypatch.setattr(
        "codeguard.security.permits.MAX_ACTIVE_PERMITS",
        2,
    )

    service.issue_permit(action, context)
    service.issue_permit(action, context)

    with pytest.raises(PermitError):
        service.issue_permit(action, context)


def test_consumption_releases_capacity(
    service,
    action,
    context,
    monkeypatch,
):
    monkeypatch.setattr(
        "codeguard.security.permits.MAX_ACTIVE_PERMITS",
        1,
    )

    first = service.issue_permit(action, context)

    service.consume_permit(first, action, context)

    second = service.issue_permit(action, context)

    assert second.nonce != first.nonce


def test_expired_records_release_capacity(
    service,
    action,
    context,
    monkeypatch,
):
    clock = [1000.0]

    monkeypatch.setattr(
        "codeguard.security.permits.MAX_ACTIVE_PERMITS",
        1,
    )

    monkeypatch.setattr(
        "codeguard.security.permits.time.time",
        lambda: clock[0],
    )

    first = service.issue_permit(action, context)

    clock[0] += 31

    second = service.issue_permit(action, context)

    assert first.nonce != second.nonce


def test_nonce_collision_fails_closed(
    service,
    action,
    context,
    monkeypatch,
):
    monkeypatch.setattr(
        "codeguard.security.permits.secrets.token_hex",
        lambda size: "a" * 64,
    )

    first = service.issue_permit(action, context)

    with pytest.raises(PermitError):
        service.issue_permit(action, context)

    service.consume_permit(first, action, context)


# Concurrency and atomic consumption


def test_concurrent_single_use(
    service,
    permit,
    action,
    context,
):
    workers = 10

    barrier = threading.Barrier(workers)

    def consume():
        barrier.wait(timeout=10)

        try:
            service.consume_permit(
                permit,
                action,
                context,
            )

            return True

        except PermitError:
            return False

    with ThreadPoolExecutor(
        max_workers=workers
    ) as executor:
        futures = [
            executor.submit(consume)
            for _ in range(workers)
        ]

        results = [
            future.result(timeout=15)
            for future in futures
        ]

    assert results.count(True) == 1
    assert results.count(False) == workers - 1


def test_concurrent_issuance(
    service,
    action,
    context,
):
    workers = 10

    def issue():
        return service.issue_permit(
            action,
            context,
        )

    with ThreadPoolExecutor(
        max_workers=workers
    ) as executor:
        futures = [
            executor.submit(issue)
            for _ in range(workers)
        ]

        permits = [
            future.result(timeout=15)
            for future in futures
        ]

    nonces = {
        permit.nonce
        for permit in permits
    }

    assert len(nonces) == workers


# Process ownership


def test_reject_foreign_process_issuance(
    service,
    action,
    context,
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "_owner_pid",
        -1,
    )

    with pytest.raises(PermitError):
        service.issue_permit(action, context)


def test_reject_foreign_process_consumption(
    service,
    permit,
    action,
    context,
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "_owner_pid",
        -1,
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            context,
        )


def test_reject_foreign_process_revocation(
    service,
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "_owner_pid",
        -1,
    )

    with pytest.raises(PermitError):
        service.revoke_all()


# Fail-closed behaviour


def test_nonce_generation_failure(
    service,
    action,
    context,
    monkeypatch,
):
    def failed_nonce(size):
        raise RuntimeError("Synthetic failure")

    monkeypatch.setattr(
        "codeguard.security.permits.secrets.token_hex",
        failed_nonce,
    )

    with pytest.raises(PermitError):
        service.issue_permit(action, context)


def test_authorization_failure_during_consumption(
    service,
    permit,
    action,
    context,
    monkeypatch,
):
    def failed_authorization(*args, **kwargs):
        raise RuntimeError("Synthetic failure")

    monkeypatch.setattr(
        service,
        "_authorize",
        failed_authorization,
    )

    with pytest.raises(PermitError):
        service.consume_permit(
            permit,
            action,
            context,
        )