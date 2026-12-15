import os
import stat

from pathlib import Path

from codeguard.core.context import canonicalize_root

from codeguard.security.repository import (
    GitRepositoryVerifier,
)


MAX_METADATA_ENTRIES = 50000
MAX_METADATA_DEPTH = 32

MAX_HEAD_BYTES = 4096
MAX_INDEX_BYTES = 128 * 1024 * 1024

REPARSE_POINT = getattr(
    stat,
    "FILE_ATTRIBUTE_REPARSE_POINT",
    0x400,
)


class MetadataError(RuntimeError):
    """Raised when repository metadata is unsupported."""


def _check_metadata(
    metadata: os.stat_result,
) -> None:
    """Reject unsupported filesystem objects."""

    if stat.S_ISLNK(metadata.st_mode):
        raise MetadataError(
            "Symbolic links are unsupported."
        )

    attributes = getattr(
        metadata,
        "st_file_attributes",
        0,
    )

    if attributes & REPARSE_POINT:
        raise MetadataError(
            "Reparse points are unsupported."
        )

    if stat.S_ISREG(metadata.st_mode):
        if metadata.st_nlink != 1:
            raise MetadataError(
                "Hard-linked metadata is unsupported."
            )

        return

    if stat.S_ISDIR(metadata.st_mode):
        return

    raise MetadataError(
        "Unsupported Git metadata object."
    )


def _require_directory(path: Path) -> None:
    """Require an existing canonical directory."""

    metadata = path.lstat()

    _check_metadata(metadata)

    if not stat.S_ISDIR(metadata.st_mode):
        raise MetadataError(
            "Required Git directory is missing."
        )

    if str(canonicalize_root(path)) != str(path):
        raise MetadataError(
            "Non-canonical Git directory."
        )


def _require_regular_file(
    path: Path,
    maximum_bytes: int,
) -> None:
    """Require a bounded regular file."""

    metadata = path.lstat()

    _check_metadata(metadata)

    if not stat.S_ISREG(metadata.st_mode):
        raise MetadataError(
            "Expected regular metadata file."
        )

    if not 0 < metadata.st_size <= maximum_bytes:
        raise MetadataError(
            "Invalid Git metadata file size."
        )


def _reject_unsupported_layout(
    git_directory: Path,
) -> None:
    """Reject metadata layouts outside the supported subset."""

    unsupported_paths = (
        "commondir",
        "config.worktree",
        "worktrees",
        "modules",
        "shallow",
        "objects/info/alternates",
        "objects/info/http-alternates",
        "info/grafts",
        "info/attributes",
        "refs/replace",
        "index.lock",
        "config.lock",
        "HEAD.lock",
    )

    for relative in unsupported_paths:

        current = git_directory
        parts = Path(relative).parts

        for index, part in enumerate(parts):

            current = current / part

            try:
                metadata = current.lstat()

            except FileNotFoundError:
                break

            _check_metadata(metadata)

            if index == len(parts) - 1:
                raise MetadataError(
                    "Unsupported repository layout."
                )

            if not stat.S_ISDIR(metadata.st_mode):
                raise MetadataError(
                    "Invalid metadata parent directory."
                )


def _inspect_metadata_tree(
    git_directory: Path,
) -> None:
    """Perform bounded metadata traversal."""

    pending = [(git_directory, 0)]
    inspected = 0

    while pending:

        directory, depth = pending.pop()

        if depth > MAX_METADATA_DEPTH:
            raise MetadataError(
                "Git metadata exceeds depth limit."
            )

        _require_directory(directory)

        with os.scandir(directory) as entries:

            names: set[str] = set()

            for entry in entries:

                inspected += 1

                if inspected > MAX_METADATA_ENTRIES:
                    raise MetadataError(
                        "Git metadata entry limit exceeded."
                    )

                name = entry.name

                if (
                    not name
                    or name in (".", "..")
                    or ":" in name
                    or name.endswith((" ", "."))
                ):
                    raise MetadataError(
                        "Unsupported metadata filename."
                    )

                normalized = name.casefold()

                if normalized in names:
                    raise MetadataError(
                        "Ambiguous metadata filenames."
                    )

                names.add(normalized)

                metadata = Path(entry.path).lstat()

                _check_metadata(metadata)

                if stat.S_ISDIR(metadata.st_mode):
                    pending.append(
                        (Path(entry.path), depth + 1)
                    )


def verify_dispatch_metadata(
    root: Path,
    git_executable: Path,
) -> None:
    """Verify supported Git metadata before dispatch."""

    try:
        if not isinstance(root, Path):
            raise MetadataError(
                "Invalid project root."
            )

        if not isinstance(git_executable, Path):
            raise MetadataError(
                "Invalid Git executable."
            )

        if not root.is_absolute():
            raise MetadataError(
                "Absolute project root required."
            )

        if not git_executable.is_absolute():
            raise MetadataError(
                "Absolute Git executable required."
            )

        canonical = canonicalize_root(root)

        if str(canonical) != str(root):
            raise MetadataError(
                "Project root changed."
            )

        git_directory = root / ".git"

        _require_directory(git_directory)
        _require_directory(git_directory / "objects")
        _require_directory(git_directory / "refs")

        _require_regular_file(
            git_directory / "HEAD",
            MAX_HEAD_BYTES,
        )

        _require_regular_file(
            git_directory / "config",
            65536,
        )

        index_path = git_directory / "index"

        try:
            index_path.lstat()

        except FileNotFoundError:
            pass

        else:
            _require_regular_file(
                index_path,
                MAX_INDEX_BYTES,
            )

        _reject_unsupported_layout(git_directory)

        _inspect_metadata_tree(git_directory)

        verifier = GitRepositoryVerifier()

        if verifier.verify(
            root,
            git_executable,
        ) is not True:
            raise MetadataError(
                "Repository configuration rejected."
            )

    except MetadataError:
        raise

    except Exception as exc:
        raise MetadataError(
            "Repository metadata verification failed."
        ) from exc