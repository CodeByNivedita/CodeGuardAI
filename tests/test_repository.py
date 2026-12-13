from pathlib import Path

import pytest

from codeguard.security.repository import (
    GitRepositoryVerifier,
    MAX_GIT_CONFIG_BYTES,
)


VALID_CONFIG = """[core]
    repositoryformatversion = 0
    filemode = false
    bare = false
    logallrefupdates = true
    symlinks = false
    ignorecase = true
[remote "origin"]
    url = https://github.com/example/project.git
    fetch = +refs/heads/*:refs/remotes/origin/*
[branch "main"]
    remote = origin
    merge = refs/heads/main
[branch "feature/safety-engine"]
    vscode-merge-base = origin/develop
"""


@pytest.fixture
def verifier():
    return GitRepositoryVerifier()


@pytest.fixture
def root(tmp_path):
    project = tmp_path / "project"
    project.mkdir()

    git = project / ".git"
    git.mkdir()

    (git / "config").write_text(
        VALID_CONFIG,
        encoding="ascii",
    )

    return project.resolve()


@pytest.fixture
def executable(tmp_path):
    path = tmp_path / "git.exe"
    path.write_bytes(b"synthetic-test-executable")

    return path.resolve()


@pytest.fixture
def config_path(root):
    return root / ".git" / "config"


# Valid configurations


def test_valid_repository(verifier, root, executable):
    assert verifier.verify(root, executable) is True


def test_minimal_configuration(
    verifier, root, executable, config_path
):
    config_path.write_text(
        "[core]\n"
        "repositoryformatversion = 0\n"
        "bare = false\n",
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is True


def test_windows_line_endings(
    verifier, root, executable, config_path
):
    config_path.write_bytes(
        VALID_CONFIG.replace("\n", "\r\n").encode("ascii")
    )

    assert verifier.verify(root, executable) is True


def test_ssh_remote(
    verifier, root, executable, config_path
):
    content = VALID_CONFIG.replace(
        "https://github.com/example/project.git",
        "git@github.com:example/project.git",
    )

    config_path.write_text(content, encoding="ascii")

    assert verifier.verify(root, executable) is True


def test_comments_supported(
    verifier, root, executable, config_path
):
    config_path.write_text(
        "# Test configuration\n"
        "; Another comment\n"
        + VALID_CONFIG,
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is True


# Missing repository metadata


def test_missing_repository(
    verifier, tmp_path, executable
):
    assert verifier.verify(
        tmp_path.resolve(), executable
    ) is False


def test_missing_config(
    verifier, root, executable, config_path
):
    config_path.unlink()

    assert verifier.verify(root, executable) is False


def test_config_is_directory(
    verifier, root, executable, config_path
):
    config_path.unlink()
    config_path.mkdir()

    assert verifier.verify(root, executable) is False


def test_git_marker_is_file(
    verifier, root, executable, config_path
):
    config_path.unlink()

    git = root / ".git"
    git.rmdir()
    git.write_text(
        "gitdir: external",
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


# Configuration integrity


@pytest.mark.parametrize(
    "content",
    [
        "",
        "   ",
        "\n\n",
        "invalid configuration",
        "[core]",
        "[core]\nbare = false\n",
        "[core]\nrepositoryformatversion = 0\n",
        "[core]\nrepositoryformatversion = 0\nbare = true\n",
        "[core]\nrepositoryformatversion = 1\nbare = false\n",
        "[core]\nrepositoryformatversion = 0\nbare = invalid\n",
        "bare = false\n",
        "[unknown]\nsetting = value\n",
    ],
)
def test_invalid_configuration(
    verifier,
    root,
    executable,
    config_path,
    content,
):
    config_path.write_text(
        content,
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


@pytest.mark.parametrize(
    "setting",
    [
        "bare = true",
        "repositoryformatversion = 2",
        "filemode = invalid",
        "symlinks = invalid",
        "ignorecase = invalid",
        "logallrefupdates = invalid",
        "unknownsetting = true",
        "hookspath = external",
        "fsmonitor = external",
        "pager = external",
        "worktree = external",
        "sshcommand = external",
    ],
)
def test_reject_unsupported_core_settings(
    verifier,
    root,
    executable,
    config_path,
    setting,
):
    content = (
        "[core]\n"
        "repositoryformatversion = 0\n"
        "bare = false\n"
        f"{setting}\n"
    )

    config_path.write_text(
        content,
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


@pytest.mark.parametrize(
    "section",
    [
        "[include]",
        '[includeIf "gitdir:example"]',
        "[alias]",
        "[credential]",
        "[filter]",
        "[diff]",
        "[merge]",
        "[extensions]",
        "[http]",
        "[transfer]",
        '[remote "untrusted"]',
        "[submodule]",
        "[unknown]",
    ],
)
def test_reject_unsupported_sections(
    verifier,
    root,
    executable,
    config_path,
    section,
):
    config_path.write_text(
        VALID_CONFIG + section + "\n",
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


def test_reject_duplicate_section(
    verifier, root, executable, config_path
):
    config_path.write_text(
        VALID_CONFIG + "[core]\n",
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


def test_reject_duplicate_setting(
    verifier, root, executable, config_path
):
    content = VALID_CONFIG.replace(
        "bare = false",
        "bare = false\nbare = false",
    )

    config_path.write_text(
        content,
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


def test_reject_case_variant_duplicate(
    verifier, root, executable, config_path
):
    content = VALID_CONFIG.replace(
        "bare = false",
        "bare = false\nBARE = false",
    )

    config_path.write_text(
        content,
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


# Remote restrictions


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/project.git",
        "http://github.com/example/project.git",
        "file:///external/project",
        "../external",
        "invalid",
        "https://github.com/example/..",
        "https://github.com/example/.",
        "https://github.com/example/project extra",
    ],
)
def test_reject_invalid_remote(
    verifier,
    root,
    executable,
    config_path,
    url,
):
    content = VALID_CONFIG.replace(
        "https://github.com/example/project.git",
        url,
    )

    config_path.write_text(
        content,
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


def test_reject_invalid_fetch_mapping(
    verifier, root, executable, config_path
):
    content = VALID_CONFIG.replace(
        "+refs/heads/*:refs/remotes/origin/*",
        "unsupported-mapping",
    )

    config_path.write_text(
        content,
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


def test_reject_unknown_remote_setting(
    verifier, root, executable, config_path
):
    content = VALID_CONFIG.replace(
        '[remote "origin"]',
        '[remote "origin"]\nunknown = value',
    )

    config_path.write_text(
        content,
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


# Branch restrictions


@pytest.mark.parametrize(
    "branch",
    [
        "../outside",
        "feature/../outside",
        "invalid branch",
        "-invalid",
        "HEAD",
        "feature//test",
        "/invalid",
        "invalid/",
        "feature;test",
        "a" * 256,
    ],
)
def test_reject_invalid_branch(
    verifier,
    root,
    executable,
    config_path,
    branch,
):
    content = VALID_CONFIG + f'[branch "{branch}"]\n'

    config_path.write_text(
        content,
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


@pytest.mark.parametrize(
    "setting",
    [
        "remote = external",
        "merge = refs/heads/other",
        "vscode-merge-base = external/main",
        "vscode-merge-base = origin/../outside",
        "unknown = value",
    ],
)
def test_reject_invalid_branch_setting(
    verifier,
    root,
    executable,
    config_path,
    setting,
):
    content = (
        VALID_CONFIG
        + '[branch "develop"]\n'
        + setting
        + "\n"
    )

    config_path.write_text(
        content,
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


# Bounded configuration parsing


def test_reject_oversized_config(
    verifier, root, executable, config_path
):
    config_path.write_bytes(
        b"x" * (MAX_GIT_CONFIG_BYTES + 1)
    )

    assert verifier.verify(root, executable) is False


def test_reject_excessive_lines(
    verifier, root, executable, config_path
):
    config_path.write_bytes(
        VALID_CONFIG.encode("ascii")
        + b"\n" * 1100
    )

    assert verifier.verify(root, executable) is False


def test_reject_oversized_line(
    verifier, root, executable, config_path
):
    config_path.write_text(
        VALID_CONFIG + "#" + "x" * 4097,
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


@pytest.mark.parametrize(
    "extra",
    [
        b"\x00",
        b"\x01",
        b"\x1b",
        b"\x7f",
        b"\xff",
        b"\rinvalid",
        b"unsupported\\\n",
    ],
)
def test_reject_unsafe_config_content(
    verifier,
    root,
    executable,
    config_path,
    extra,
):
    config_path.write_bytes(
        VALID_CONFIG.encode("ascii") + extra
    )

    assert verifier.verify(root, executable) is False


# Unsupported repository layouts


@pytest.mark.parametrize(
    "relative_path",
    [
        "commondir",
        "config.worktree",
        "objects/info/alternates",
        "objects/info/http-alternates",
    ],
)
def test_reject_unsupported_metadata(
    verifier,
    root,
    executable,
    relative_path,
):
    path = root / ".git" / relative_path

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        "synthetic metadata",
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False


def test_reject_hardlinked_config(
    verifier,
    root,
    executable,
    config_path,
    tmp_path,
):
    link = tmp_path / "config-copy"

    try:
        link.hardlink_to(config_path)

    except OSError as exc:
        pytest.skip(
            f"Hard links unavailable: {exc}"
        )

    assert verifier.verify(root, executable) is False


def test_reject_symlinked_config(
    verifier,
    root,
    executable,
    config_path,
    tmp_path,
):
    external = tmp_path / "external-config"

    external.write_text(
        VALID_CONFIG,
        encoding="ascii",
    )

    config_path.unlink()

    try:
        config_path.symlink_to(external)

    except (OSError, NotImplementedError) as exc:
        pytest.skip(
            f"Symbolic links unavailable: {exc}"
        )

    assert verifier.verify(root, executable) is False


# Invalid input types


@pytest.mark.parametrize(
    "invalid_root",
    [
        None,
        "",
        123,
        {},
        Path("relative"),
    ],
)
def test_reject_invalid_root(
    verifier,
    executable,
    invalid_root,
):
    assert verifier.verify(
        invalid_root,
        executable,
    ) is False


@pytest.mark.parametrize(
    "invalid_executable",
    [
        None,
        "",
        123,
        {},
        Path("git.exe"),
    ],
)
def test_reject_invalid_executable(
    verifier,
    root,
    invalid_executable,
):
    assert verifier.verify(
        root,
        invalid_executable,
    ) is False


# Fail-closed behaviour


def test_deny_configuration_read_failure(
    verifier,
    root,
    executable,
    monkeypatch,
):
    def failed_read(*args, **kwargs):
        raise PermissionError("Synthetic read failure")

    monkeypatch.setattr(
        "codeguard.security.repository._read_git_config",
        failed_read,
    )

    assert verifier.verify(root, executable) is False


def test_revalidate_changed_configuration(
    verifier,
    root,
    executable,
    config_path,
):
    assert verifier.verify(root, executable) is True

    config_path.write_text(
        VALID_CONFIG + "[unsupported]\n",
        encoding="ascii",
    )

    assert verifier.verify(root, executable) is False