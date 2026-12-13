import json
import os
from pathlib import Path

import pytest

from codeguard.security.config import (
    MAX_CONFIG_BYTES,
    PolicyConfigError,
    SafetyConfig,
    compute_policy_hash,
    parse_policy_config,
    validate_policy_config,
)


@pytest.fixture
def valid_data():
    return {
        "schema_version": 1,
        "policy_version": "1.0.0",
        "default_decision": "DENY",
        "allowed_operations": [
            "git_status",
            "current_branch",
        ],
        "trusted_roots": [],
        "trusted_git_executable": None,
        "trusted_git_sha256": None,
        "permit_ttl_seconds": 30,
    }


@pytest.fixture
def config(valid_data):
    return parse_policy_config(
        json.dumps(valid_data)
    )


# Valid configuration

def test_valid_configuration(config):
    assert isinstance(config, SafetyConfig)
    assert config.default_decision == "DENY"
    assert config.permit_ttl_seconds == 30
    assert config.trusted_roots == ()


def test_example_configuration():
    path = (
        Path(__file__).resolve().parents[1]
        / "config"
        / "safety.example.json"
    )

    config = parse_policy_config(
        path.read_text(encoding="utf-8")
    )

    assert config.default_decision == "DENY"
    assert config.trusted_roots == ()
    assert config.trusted_git_executable is None
    assert config.trusted_git_sha256 is None


def test_valid_trusted_root(valid_data, tmp_path):
    root = tmp_path / "project"
    root.mkdir()

    valid_data["trusted_roots"] = [
        str(root.resolve())
    ]

    config = parse_policy_config(
        json.dumps(valid_data)
    )

    assert config.trusted_roots == (
        str(root.resolve()),
    )


def test_valid_revalidation(config):
    validated = validate_policy_config(config)

    assert validated == config


def test_empty_operations(valid_data):
    valid_data["allowed_operations"] = []

    config = parse_policy_config(
        json.dumps(valid_data)
    )

    assert config.allowed_operations == ()


# Missing and unexpected fields

@pytest.mark.parametrize(
    "field",
    [
        "schema_version",
        "policy_version",
        "default_decision",
        "allowed_operations",
        "trusted_roots",
        "trusted_git_executable",
        "trusted_git_sha256",
        "permit_ttl_seconds",
    ],
)
def test_missing_required_field(valid_data, field):
    del valid_data[field]

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


def test_unknown_field(valid_data):
    valid_data["bypass_security"] = True

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


def test_duplicate_json_key(valid_data):
    raw = json.dumps(valid_data)

    raw = (
        '{"default_decision":"ALLOW",'
        + raw[1:]
    )

    with pytest.raises(PolicyConfigError):
        parse_policy_config(raw)


# Malformed input

@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "{",
        "invalid json",
        "[]",
        "null",
        "true",
        "123",
        "{}",
        None,
        123,
        b"{}",
    ],
)
def test_invalid_configuration_input(raw):
    with pytest.raises(PolicyConfigError):
        parse_policy_config(raw)


def test_oversized_configuration():
    raw = "x" * (MAX_CONFIG_BYTES + 1)

    with pytest.raises(PolicyConfigError):
        parse_policy_config(raw)


def test_oversized_utf8_configuration(valid_data):
    valid_data["extra"] = "é" * 40000

    raw = json.dumps(
        valid_data,
        ensure_ascii=False,
    )

    assert len(raw) < MAX_CONFIG_BYTES
    assert len(raw.encode("utf-8")) > MAX_CONFIG_BYTES

    with pytest.raises(PolicyConfigError):
        parse_policy_config(raw)


# Default-deny enforcement

@pytest.mark.parametrize(
    "decision",
    [
        "ALLOW",
        "REQUIRE_APPROVAL",
        "allow",
        "deny",
        "",
        None,
        True,
    ],
)
def test_reject_unsafe_default(valid_data, decision):
    valid_data["default_decision"] = decision

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


@pytest.mark.parametrize(
    "version",
    [0, 2, -1, "1", True, 1.0, None],
)
def test_invalid_schema_version(valid_data, version):
    valid_data["schema_version"] = version

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


@pytest.mark.parametrize(
    "version",
    ["2.0.0", "latest", "", None, 1],
)
def test_invalid_policy_version(valid_data, version):
    valid_data["policy_version"] = version

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


# Operation restrictions

@pytest.mark.parametrize(
    "operations",
    [
        ["git_push"],
        ["git_reset"],
        ["execute_shell"],
        ["git_status", "git_push"],
        ["git_status", "git_status"],
        ["current_branch", "current_branch"],
        ["git_status", "current_branch", "git_push"],
        ["GIT_STATUS"],
        [None],
        [123],
        "git_status",
        None,
    ],
)
def test_invalid_operations(valid_data, operations):
    valid_data["allowed_operations"] = operations

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


# Permit lifetime restrictions

@pytest.mark.parametrize(
    "ttl",
    [0, -1, 61, 1000, "30", True, 1.5, None],
)
def test_invalid_permit_ttl(valid_data, ttl):
    valid_data["permit_ttl_seconds"] = ttl

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


@pytest.mark.parametrize("ttl", [1, 30, 60])
def test_valid_permit_ttl(valid_data, ttl):
    valid_data["permit_ttl_seconds"] = ttl

    config = parse_policy_config(
        json.dumps(valid_data)
    )

    assert config.permit_ttl_seconds == ttl


# Trusted project scope

@pytest.mark.parametrize(
    "roots",
    [
        [""],
        ["   "],
        ["."],
        [".."],
        ["../project"],
        ["relative/project"],
        ["invalid\x00path"],
        [None],
        [123],
        None,
        "project",
    ],
)
def test_invalid_trusted_roots(valid_data, roots):
    valid_data["trusted_roots"] = roots

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


def test_duplicate_trusted_roots(valid_data, tmp_path):
    root = str(tmp_path.resolve())

    valid_data["trusted_roots"] = [root, root]

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


def test_missing_trusted_root(valid_data, tmp_path):
    valid_data["trusted_roots"] = [
        str(tmp_path / "missing")
    ]

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


def test_filesystem_root_rejected(valid_data, tmp_path):
    valid_data["trusted_roots"] = [
        tmp_path.resolve().anchor
    ]

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


def test_file_as_trusted_root(valid_data, tmp_path):
    file = tmp_path / "example.txt"
    file.write_text("test", encoding="utf-8")

    valid_data["trusted_roots"] = [str(file)]

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


def test_root_traversal(valid_data, tmp_path):
    valid_data["trusted_roots"] = [
        os.path.join(str(tmp_path), "..")
    ]

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


def test_too_many_roots(valid_data, tmp_path):
    roots = []

    for index in range(33):
        root = tmp_path / f"project_{index}"
        root.mkdir()
        roots.append(str(root.resolve()))

    valid_data["trusted_roots"] = roots

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


# Git executable configuration

def test_missing_git_digest(valid_data, tmp_path):
    valid_data["trusted_git_executable"] = str(
        tmp_path / "git.exe"
    )

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


def test_missing_git_executable(valid_data):
    valid_data["trusted_git_sha256"] = "a" * 64

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


@pytest.mark.parametrize(
    "digest",
    [
        "",
        "abc",
        "a" * 63,
        "a" * 65,
        "A" * 64,
        "z" * 64,
        123,
    ],
)
def test_invalid_git_digest(
    valid_data,
    tmp_path,
    digest,
):
    valid_data["trusted_git_executable"] = str(
        tmp_path / "git.exe"
    )

    valid_data["trusted_git_sha256"] = digest

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


@pytest.mark.parametrize(
    "executable",
    [
        "git",
        "git.exe",
        "../git.exe",
        "tools/git.exe",
        "invalid\x00git.exe",
    ],
)
def test_invalid_executable_path(
    valid_data,
    executable,
):
    valid_data["trusted_git_executable"] = executable
    valid_data["trusted_git_sha256"] = "a" * 64

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


def test_reject_unexpected_executable(
    valid_data,
    tmp_path,
):
    valid_data["trusted_git_executable"] = str(
        tmp_path / "unknown.exe"
    )

    valid_data["trusted_git_sha256"] = "a" * 64

    with pytest.raises(PolicyConfigError):
        parse_policy_config(json.dumps(valid_data))


# Policy hashing

def test_policy_hash_length(config):
    digest = compute_policy_hash(config)

    assert len(digest) == 64
    assert all(
        character in "0123456789abcdef"
        for character in digest
    )


def test_policy_hash_deterministic(config):
    assert (
        compute_policy_hash(config)
        == compute_policy_hash(config)
    )


def test_policy_hash_changes_with_ttl(
    valid_data,
    config,
):
    valid_data["permit_ttl_seconds"] = 15

    changed = parse_policy_config(
        json.dumps(valid_data)
    )

    assert (
        compute_policy_hash(config)
        != compute_policy_hash(changed)
    )


def test_policy_hash_changes_with_operations(
    valid_data,
    config,
):
    valid_data["allowed_operations"] = ["git_status"]

    changed = parse_policy_config(
        json.dumps(valid_data)
    )

    assert (
        compute_policy_hash(config)
        != compute_policy_hash(changed)
    )


def test_policy_hash_changes_with_scope(
    valid_data,
    config,
    tmp_path,
):
    valid_data["trusted_roots"] = [
        str(tmp_path.resolve())
    ]

    changed = parse_policy_config(
        json.dumps(valid_data)
    )

    assert (
        compute_policy_hash(config)
        != compute_policy_hash(changed)
    )


def test_operation_order_does_not_change_hash(
    valid_data,
    config,
):
    valid_data["allowed_operations"].reverse()

    reordered = parse_policy_config(
        json.dumps(valid_data)
    )

    assert (
        compute_policy_hash(config)
        == compute_policy_hash(reordered)
    )


# Configuration tampering

@pytest.mark.parametrize(
    "changes",
    [
        {"default_decision": "ALLOW"},
        {"permit_ttl_seconds": 999},
        {"allowed_operations": ("git_push",)},
        {"schema_version": 2},
        {"schema_version": True},
        {"trusted_roots": ("../outside",)},
        {"unexpected_field": True},
    ],
)
def test_reject_tampered_configuration(
    config,
    changes,
):
    tampered = config.model_copy(update=changes)

    with pytest.raises(PolicyConfigError):
        validate_policy_config(tampered)


def test_reject_dictionary_configuration(valid_data):
    with pytest.raises(PolicyConfigError):
        validate_policy_config(valid_data)


def test_reject_hashing_tampered_config(config):
    tampered = config.model_copy(
        update={"default_decision": "ALLOW"}
    )

    with pytest.raises(PolicyConfigError):
        compute_policy_hash(tampered)


def test_reject_removed_trusted_root(valid_data, tmp_path):
    root = tmp_path / "temporary_project"
    root.mkdir()

    valid_data["trusted_roots"] = [
        str(root.resolve())
    ]

    config = parse_policy_config(
        json.dumps(valid_data)
    )

    root.rmdir()

    with pytest.raises(PolicyConfigError):
        validate_policy_config(config)