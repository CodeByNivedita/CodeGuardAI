import os

import pytest

from codeguard.execution.environment import (
    EnvironmentSecurityError,
    build_git_environment,
)


def test_environment_is_dictionary():
    environment = build_git_environment()

    assert isinstance(environment, dict)


def test_fresh_environment():
    first = build_git_environment()
    second = build_git_environment()

    assert first is not second
    assert first == second


def test_environment_mutation_isolated():
    first = build_git_environment()

    first["UNTRUSTED"] = "value"

    second = build_git_environment()

    assert "UNTRUSTED" not in second


@pytest.mark.parametrize(
    "key",
    [
        "PATH",
        "PYTHONPATH",
        "PYTHONHOME",
        "HOME",
        "USERPROFILE",
        "GITHUB_TOKEN",
        "OPENAI_API_KEY",
        "AWS_SECRET_ACCESS_KEY",
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_EXEC_PATH",
        "GIT_SSH",
        "GIT_SSH_COMMAND",
        "GIT_ASKPASS",
        "SSH_ASKPASS",
        "SSH_AUTH_SOCK",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_KEY_0",
        "GIT_CONFIG_VALUE_0",
        "GIT_CONFIG_PARAMETERS",
        "GIT_EXTERNAL_DIFF",
        "GIT_TRACE",
        "GIT_TRACE2",
        "GIT_EDITOR",
        "EDITOR",
        "LD_PRELOAD",
        "DYLD_INSERT_LIBRARIES",
    ],
)
def test_untrusted_variables_excluded(monkeypatch, key):
    monkeypatch.setenv(key, "synthetic-untrusted-value")

    environment = build_git_environment()

    assert key not in environment
    assert "synthetic-untrusted-value" not in (
        environment.values()
    )


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("GIT_CONFIG_NOSYSTEM", "1"),
        ("GIT_CONFIG_GLOBAL", os.devnull),
        ("GIT_ATTR_NOSYSTEM", "1"),
        ("GIT_TERMINAL_PROMPT", "0"),
        ("GIT_OPTIONAL_LOCKS", "0"),
        ("GIT_NO_LAZY_FETCH", "1"),
        ("GIT_NO_REPLACE_OBJECTS", "1"),
        ("GIT_ALLOW_PROTOCOL", ""),
        ("GIT_PROTOCOL_FROM_USER", "0"),
        ("GIT_PAGER", ""),
        ("PAGER", ""),
        ("TERM", "dumb"),
        ("NO_COLOR", "1"),
        ("LC_ALL", "C"),
        ("LANG", "C"),
    ],
)
def test_security_settings(monkeypatch, key, expected):
    monkeypatch.setenv(key, "untrusted")

    environment = build_git_environment()

    assert environment[key] == expected


def test_parent_environment_unchanged():
    original = dict(os.environ)

    build_git_environment()

    assert dict(os.environ) == original


def test_all_environment_values_are_strings():
    environment = build_git_environment()

    for key, value in environment.items():
        assert type(key) is str
        assert type(value) is str


def test_no_null_characters():
    environment = build_git_environment()

    for key, value in environment.items():
        assert "\x00" not in key
        assert "\x00" not in value


def test_exact_environment_allowlist():
    expected = {
        "GIT_CONFIG_NOSYSTEM",
        "GIT_CONFIG_GLOBAL",
        "GIT_ATTR_NOSYSTEM",
        "GIT_TERMINAL_PROMPT",
        "GIT_OPTIONAL_LOCKS",
        "GIT_NO_LAZY_FETCH",
        "GIT_NO_REPLACE_OBJECTS",
        "GIT_ALLOW_PROTOCOL",
        "GIT_PROTOCOL_FROM_USER",
        "GIT_PAGER",
        "PAGER",
        "TERM",
        "NO_COLOR",
        "LC_ALL",
        "LANG",
    }

    if os.name == "nt":
        expected.update({"SystemRoot", "WINDIR"})

    environment = build_git_environment()

    assert set(environment) == expected


@pytest.mark.skipif(
    os.name != "nt",
    reason="Windows-specific environment test",
)
def test_windows_system_directory():
    environment = build_git_environment()

    assert os.path.isabs(environment["SystemRoot"])
    assert os.path.isdir(environment["SystemRoot"])

    assert environment["SystemRoot"] == (
        environment["WINDIR"]
    )


@pytest.mark.skipif(
    os.name != "nt",
    reason="Windows-specific environment test",
)
def test_windows_directory_failure(monkeypatch):
    def fail_directory():
        raise OSError("Synthetic failure")

    monkeypatch.setattr(
        "codeguard.execution.environment._windows_directory",
        fail_directory,
    )

    with pytest.raises(EnvironmentSecurityError):
        build_git_environment()