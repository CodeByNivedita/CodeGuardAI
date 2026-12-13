
import hashlib
import os
import platform
import shutil
import stat
import sys
from pathlib import Path
from typing import Literal

from codeguard.schemas.context import (
    GitContext,
    ProjectContext,
    ToolInfo,
)


# Supported project manifests

PYTHON_MANIFESTS = (
    "pyproject.toml",
    "requirements.txt",
    "setup.py",
    "setup.cfg",
    "Pipfile",
    "poetry.lock",
)

JAVASCRIPT_MANIFESTS = (
    "package.json",
    "package-lock.json",
)

TYPESCRIPT_MANIFESTS = (
    "tsconfig.json",
)

SUPPORTED_MANIFESTS = (
    PYTHON_MANIFESTS
    + JAVASCRIPT_MANIFESTS
    + TYPESCRIPT_MANIFESTS
)


class ContextError(ValueError):
    """Raised when project context cannot be safely determined."""


def _is_unsafe_path(metadata: os.stat_result) -> bool:
    """Identify symbolic links and Windows reparse points."""

    attributes = getattr(
        metadata,
        "st_file_attributes",
        0,
    )

    reparse_flag = getattr(
        stat,
        "FILE_ATTRIBUTE_REPARSE_POINT",
        0x400,
    )

    return (
        stat.S_ISLNK(metadata.st_mode)
        or bool(attributes & reparse_flag)
    )


def _validate_windows_path(path: Path) -> None:
    """Reject unsupported Windows path formats."""

    if path.drive.startswith("\\\\"):
        raise ContextError(
            "Network and device paths are unsupported."
        )

    if path.drive and not path.root:
        raise ContextError(
            "Drive-relative paths are unsupported."
        )

    if path.root and not path.drive:
        raise ContextError(
            "Root-relative Windows paths are unsupported."
        )

    for part in path.parts:
        if part == path.anchor:
            continue

        if ":" in part or part.endswith((".", " ")):
            raise ContextError(
                "Unsupported Windows path."
            )

        if hasattr(os.path, "isreserved"):
            reserved = os.path.isreserved(part)
        else:
            reserved = Path(part).is_reserved()

        if reserved:
            raise ContextError(
                "Reserved Windows path."
            )


def canonicalize_root(project_root: str | Path) -> Path:
    """Validate and resolve a local project directory."""

    if not str(project_root).strip():
        raise ContextError("Project root cannot be empty.")

    if "\x00" in str(project_root):
        raise ContextError("Invalid project path.")

    path = Path(project_root)

    if ".." in path.parts:
        raise ContextError(
            "Path traversal is not allowed."
        )

    if os.name == "nt":
        _validate_windows_path(path)

    try:
        absolute_path = path.absolute()

        if os.name == "nt":
            _validate_windows_path(absolute_path)

        # Inspect every parent component.
        for component in reversed(
            (absolute_path, *absolute_path.parents)
        ):
            metadata = component.lstat()

            if _is_unsafe_path(metadata):
                raise ContextError(
                    "Symbolic links and reparse points "
                    "are unsupported."
                )

            if not stat.S_ISDIR(metadata.st_mode):
                raise ContextError(
                    "Project path must contain directories."
                )

        canonical_path = absolute_path.resolve(strict=True)

        if not canonical_path.is_dir():
            raise ContextError(
                "Project root must be a directory."
            )

        if os.name == "nt":
            _validate_windows_path(canonical_path)

        if len(str(canonical_path)) > 4096:
            raise ContextError(
                "Project path exceeds supported length."
            )

        return canonical_path

    except (OSError, RuntimeError) as exc:
        raise ContextError(
            "Unable to safely resolve project root."
        ) from exc


def discover_repo(project_root: str | Path) -> GitContext:
    """Detect Git metadata within the supplied project root."""

    root = canonicalize_root(project_root)
    git_path = root / ".git"

    try:
        metadata = git_path.lstat()

    except FileNotFoundError:
        return GitContext(
            repository_status="not_detected"
        )

    except OSError:
        return GitContext(
            repository_status="unknown"
        )

    if _is_unsafe_path(metadata):
        return GitContext(
            repository_status="unsupported"
        )

    if not stat.S_ISDIR(metadata.st_mode):
        return GitContext(
            repository_status="unsupported"
        )

    # Repository marker detected.
    # Full Git validation and execution are deferred.
    return GitContext(
        repository_status="detected",
        branch=None,
        is_dirty=None,
    )


def detect_manifests(
    project_root: str | Path,
) -> tuple[str, ...]:
    """Detect supported manifests without reading contents."""

    root = canonicalize_root(project_root)
    detected: list[str] = []

    for name in SUPPORTED_MANIFESTS:
        manifest_path = root / name

        try:
            metadata = manifest_path.lstat()

        except FileNotFoundError:
            continue

        except OSError as exc:
            raise ContextError(
                "Unable to inspect project manifest."
            ) from exc

        if _is_unsafe_path(metadata):
            raise ContextError(
                "Unsafe manifest path detected."
            )

        if stat.S_ISREG(metadata.st_mode):
            detected.append(name)

    return tuple(detected)


def detect_language(
    manifests: tuple[str, ...],
) -> Literal[
    "python",
    "javascript",
    "typescript",
    "mixed",
    "unknown",
]:
    """Infer project language from supported manifests."""

    python_detected = any(
        name in manifests
        for name in PYTHON_MANIFESTS
    )

    javascript_detected = any(
        name in manifests
        for name in JAVASCRIPT_MANIFESTS
    )

    typescript_detected = any(
        name in manifests
        for name in TYPESCRIPT_MANIFESTS
    )

    if python_detected and (
        javascript_detected or typescript_detected
    ):
        return "mixed"

    if python_detected:
        return "python"

    if typescript_detected:
        return "typescript"

    if javascript_detected:
        return "javascript"

    return "unknown"


def detect_tools() -> tuple[ToolInfo, ...]:
    """Discover development tools without executing them."""

    tools = [
        ToolInfo(
            name="python",
            path=sys.executable or None,
        )
    ]

    for name in ("git", "docker", "node", "npm"):
        tool_path = shutil.which(name)

        tools.append(
            ToolInfo(
                name=name,
                path=tool_path,
            )
        )

    return tuple(tools)


def detect_os() -> str:
    """Detect the host operating system."""

    return platform.system() or "unknown"


def detect_shell() -> Literal["unknown"]:
    """Report unknown when the active shell cannot be verified."""

    return "unknown"


def inspect_context(
    project_root: str | Path = ".",
) -> ProjectContext:
    """Collect read-only project and environment metadata."""

    root = canonicalize_root(project_root)
    canonical_root = str(root)

    project_id = hashlib.sha256(
        os.path.normcase(canonical_root).encode("utf-8")
    ).hexdigest()

    manifests = detect_manifests(root)

    return ProjectContext(
        project_id=project_id,
        canonical_root=canonical_root,
        os=detect_os(),
        os_version=platform.release(),
        architecture=platform.machine(),
        python_version=platform.python_version(),
        shell=detect_shell(),
        language=detect_language(manifests),
        manifests=manifests,
        available_tools=detect_tools(),
        git=discover_repo(root),
    )
