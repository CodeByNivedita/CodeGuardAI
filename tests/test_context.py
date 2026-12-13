
import os
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from codeguard.core.context import (
    ContextError,
    _is_unsafe_path,
    canonicalize_root,
    detect_language,
    detect_manifests,
    detect_os,
    detect_shell,
    detect_tools,
    discover_repo,
    inspect_context,
)

from codeguard.schemas.context import (
    GitContext,
    ProjectContext,
    ToolInfo,
)


# Canonical root validation

def test_canonical_root(tmp_path):
    assert canonicalize_root(tmp_path) == tmp_path.resolve()


def test_nonexistent_root(tmp_path):
    with pytest.raises(ContextError):
        canonicalize_root(tmp_path / "missing")


def test_file_as_root(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_text("test")

    with pytest.raises(ContextError):
        canonicalize_root(file_path)


def test_path_traversal(tmp_path):
    with pytest.raises(ContextError):
        canonicalize_root(tmp_path / "..")


@pytest.mark.parametrize("path", ["", "   ", "invalid\x00path"])
def test_invalid_root(path):
    with pytest.raises(ContextError):
        canonicalize_root(path)


@pytest.mark.skipif(
    os.name != "nt",
    reason="Windows-specific path validation",
)
@pytest.mark.parametrize(
    "path",
    [
        "C:relative",
        "\\relative",
        "C:\\CON",
        "C:\\NUL",
        "C:\\project\\file:stream",
        "C:\\project\\folder.",
        "\\\\server\\share",
        "\\\\?\\C:\\project",
    ],
)
def test_unsafe_windows_paths(path):
    with pytest.raises(ContextError):
        canonicalize_root(path)


def test_reparse_point_detection():
    metadata = SimpleNamespace(
        st_mode=stat.S_IFDIR,
        st_file_attributes=0x400,
    )

    assert _is_unsafe_path(metadata)


def test_symlink_metadata_detection():
    metadata = SimpleNamespace(
        st_mode=stat.S_IFLNK,
        st_file_attributes=0,
    )

    assert _is_unsafe_path(metadata)


def create_symlink(link, target, directory=False):
    try:
        link.symlink_to(
            target,
            target_is_directory=directory,
        )
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic link creation unavailable")


def test_symlink_root(tmp_path):
    target = tmp_path / "target"
    target.mkdir()

    link = tmp_path / "link"
    create_symlink(link, target, directory=True)

    with pytest.raises(ContextError):
        canonicalize_root(link)


def test_symlink_parent(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (target / "child").mkdir()

    link = tmp_path / "link"
    create_symlink(link, target, directory=True)

    with pytest.raises(ContextError):
        canonicalize_root(link / "child")


# Git repository discovery

def test_git_repository_detected(tmp_path):
    (tmp_path / ".git").mkdir()

    result = discover_repo(tmp_path)

    assert result.repository_status == "detected"
    assert result.branch is None
    assert result.is_dirty is None


def test_git_repository_not_detected(tmp_path):
    result = discover_repo(tmp_path)

    assert result.repository_status == "not_detected"


def test_git_pointer_file_unsupported(tmp_path):
    (tmp_path / ".git").write_text(
        "gitdir: ../external"
    )

    result = discover_repo(tmp_path)

    assert result.repository_status == "unsupported"


def test_git_symlink_unsupported(tmp_path):
    target = tmp_path / "metadata"
    target.mkdir()

    create_symlink(
        tmp_path / ".git",
        target,
        directory=True,
    )

    result = discover_repo(tmp_path)

    assert result.repository_status == "unsupported"


# Manifest discovery

def test_manifest_detection(tmp_path):
    (tmp_path / "pyproject.toml").touch()
    (tmp_path / "requirements.txt").touch()
    (tmp_path / "unrelated.txt").touch()

    assert detect_manifests(tmp_path) == (
        "pyproject.toml",
        "requirements.txt",
    )


def test_empty_manifest_detection(tmp_path):
    assert detect_manifests(tmp_path) == ()


def test_manifest_directory_ignored(tmp_path):
    (tmp_path / "pyproject.toml").mkdir()

    assert detect_manifests(tmp_path) == ()


def test_nested_manifest_ignored(tmp_path):
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "package.json").touch()

    assert detect_manifests(tmp_path) == ()


def test_manifest_symlink_rejected(tmp_path):
    target = tmp_path / "external.txt"
    target.touch()

    create_symlink(
        tmp_path / "requirements.txt",
        target,
    )

    with pytest.raises(ContextError):
        detect_manifests(tmp_path)


# Language detection

@pytest.mark.parametrize(
    "manifests, expected",
    [
        ((), "unknown"),
        (("pyproject.toml",), "python"),
        (("requirements.txt",), "python"),
        (("setup.py",), "python"),
        (("package.json",), "javascript"),
        (("package-lock.json",), "javascript"),
        (("tsconfig.json",), "typescript"),
        (
            ("package.json", "tsconfig.json"),
            "typescript",
        ),
        (
            ("pyproject.toml", "package.json"),
            "mixed",
        ),
        (
            ("requirements.txt", "tsconfig.json"),
            "mixed",
        ),
        (("unrelated.txt",), "unknown"),
    ],
)
def test_language_detection(manifests, expected):
    assert detect_language(manifests) == expected


# Environment and tool discovery

def test_os_detection():
    assert isinstance(detect_os(), str)
    assert detect_os()


def test_shell_unknown():
    assert detect_shell() == "unknown"


def test_tools_detected(monkeypatch, tmp_path):
    fake_git = str(tmp_path / "git.exe")

    monkeypatch.setattr(
        "codeguard.core.context.shutil.which",
        lambda name: fake_git if name == "git" else None,
    )

    tools = {
        tool.name: tool
        for tool in detect_tools()
    }

    assert len(tools) == 5

    assert tools["python"].path == sys.executable
    assert tools["git"].path == fake_git
    assert tools["git"].available is True

    assert tools["docker"].available is False
    assert tools["node"].available is False
    assert tools["npm"].available is False


# Complete context inspection

def test_inspect_context(tmp_path):
    (tmp_path / "pyproject.toml").touch()
    (tmp_path / ".git").mkdir()

    context = inspect_context(tmp_path)

    assert isinstance(context, ProjectContext)
    assert context.schema_version == 1
    assert len(context.project_id) == 64
    assert context.canonical_root == str(tmp_path.resolve())
    assert context.language == "python"
    assert context.shell == "unknown"
    assert context.git.repository_status == "detected"
    assert len(context.available_tools) == 5


def test_project_id_is_stable(tmp_path):
    first = inspect_context(tmp_path)
    second = inspect_context(tmp_path)

    assert first.project_id == second.project_id


def test_different_project_ids(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"

    first.mkdir()
    second.mkdir()

    assert (
        inspect_context(first).project_id
        != inspect_context(second).project_id
    )


def test_context_does_not_modify_project(tmp_path):
    manifest = tmp_path / "pyproject.toml"
    manifest.write_text("[project]\nname = 'sample'\n")

    original_content = manifest.read_bytes()
    original_files = set(tmp_path.iterdir())
    original_mtime = manifest.stat().st_mtime_ns

    inspect_context(tmp_path)

    assert set(tmp_path.iterdir()) == original_files
    assert manifest.read_bytes() == original_content
    assert manifest.stat().st_mtime_ns == original_mtime


def test_no_subprocess_execution(monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("Context inspection attempted execution")

    monkeypatch.setattr(
        subprocess,
        "Popen",
        forbidden,
    )

    monkeypatch.setattr(
        os,
        "system",
        forbidden,
    )

    inspect_context(tmp_path)


# Context schema validation

def test_invalid_tool_name():
    with pytest.raises(ValidationError):
        ToolInfo(name="unknown_tool")


def test_extra_schema_fields():
    with pytest.raises(ValidationError):
        GitContext(approved=True)


def test_immutable_context(tmp_path):
    context = inspect_context(tmp_path)

    with pytest.raises(ValidationError):
        context.language = "python"


def test_invalid_git_status():
    with pytest.raises(ValidationError):
        GitContext(repository_status="invalid")


def test_strict_dirty_state():
    with pytest.raises(ValidationError):
        GitContext(is_dirty="yes")

@pytest.mark.parametrize(
    "value",
    [
        "\x1b[31mMalicious output",
        "\x1b[2J",
        "hello\nworld",
        "hello\rworld",
        "hello\x00world",
        "hello\x07world",
        "hello\u202eworld",
    ],
)
def test_safe_text_control_characters(value):
    from codeguard.cli import safe_text

    result = safe_text(value).plain

    assert all(char.isprintable() for char in result)


def test_safe_text_preserves_normal_text():
    from codeguard.cli import safe_text

    value = "CodeGuard AI [green]"

    assert safe_text(value).plain == value
