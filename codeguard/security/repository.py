import re
import stat

from pathlib import Path

from codeguard.core.context import (
    ContextError,
    canonicalize_root,
    discover_repo,
)


MAX_GIT_CONFIG_BYTES = 65536
MAX_CONFIG_LINES = 1024
MAX_LINE_LENGTH = 4096


CORE_SETTINGS = {
    "repositoryformatversion": frozenset({"0"}),
    "filemode": frozenset({"true", "false"}),
    "bare": frozenset({"false"}),
    "logallrefupdates": frozenset({"true", "false"}),
    "symlinks": frozenset({"true", "false"}),
    "ignorecase": frozenset({"true", "false"}),
}

REQUIRED_CORE_SETTINGS = frozenset(
    {
        "repositoryformatversion",
        "bare",
    }
)

BRANCH_PATTERN = re.compile(
    r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*"
)

BRANCH_SECTION_PATTERN = re.compile(
    r'\[branch "([A-Za-z0-9_/-]+)"\]'
)

SETTING_PATTERN = re.compile(
    r"([A-Za-z][A-Za-z0-9-]*)[ \t]*=[ \t]*(.+)"
)

REMOTE_URL_PATTERN = re.compile(
    r"(?:https://github\.com/|git@github\.com:)"
    r"[A-Za-z0-9_-]+/"
    r"[A-Za-z0-9_.-]+"
)


def _is_unsafe_metadata(metadata) -> bool:
    """Reject symbolic links and Windows reparse points."""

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


def _valid_branch_name(name: str) -> bool:
    """Accept a restricted subset of branch names."""

    if not name or len(name) > 255:
        return False

    if name.startswith("-"):
        return False

    if name == "HEAD":
        return False

    return BRANCH_PATTERN.fullmatch(name) is not None


def _validate_remote_setting(
    key: str,
    value: str,
) -> bool:
    """Validate supported origin metadata."""

    if key == "url":
        if REMOTE_URL_PATTERN.fullmatch(value) is None:
            return False

        repository_name = value.rsplit("/", 1)[-1]

        return repository_name not in (".", "..")

    if key == "fetch":
        return (
            value
            == "+refs/heads/*:refs/remotes/origin/*"
        )

    return False


def _validate_branch_setting(
    branch: str,
    key: str,
    value: str,
) -> bool:
    """Validate supported branch tracking metadata."""

    if key == "remote":
        return value == "origin"

    if key == "merge":
        return value == f"refs/heads/{branch}"

    if key == "vscode-merge-base":
        if not value.startswith("origin/"):
            return False

        base_branch = value.removeprefix("origin/")

        return _valid_branch_name(base_branch)

    return False


def _validate_config_text(text: str) -> bool:
    """Validate a deliberately restricted Git config subset."""

    if not text.strip():
        return False

    # Reject unsupported control characters.
    if any(
        (
            ord(character) < 32
            and character not in "\r\n\t"
        )
        or ord(character) == 127
        for character in text
    ):
        return False

    # Support Windows and Unix line endings only.
    normalized = text.replace("\r\n", "\n")

    if "\r" in normalized:
        return False

    lines = normalized.split("\n")

    if len(lines) > MAX_CONFIG_LINES:
        return False

    section = None
    branch = None

    seen_sections: set[str] = set()
    seen_settings: set[tuple[str, str]] = set()
    core_keys: set[str] = set()

    for raw_line in lines:

        if len(raw_line) > MAX_LINE_LENGTH:
            return False

        line = raw_line.strip(" \t")

        if not line:
            continue

        # Continuations and escaping are unsupported.
        if "\\" in line:
            return False

        if line.startswith(("#", ";")):
            continue

        if line.startswith("["):

            if line in seen_sections:
                return False

            seen_sections.add(line)

            if line == "[core]":
                section = "core"
                branch = None
                continue

            if line == '[remote "origin"]':
                section = "remote"
                branch = None
                continue

            match = BRANCH_SECTION_PATTERN.fullmatch(
                line
            )

            if match is not None:
                branch = match.group(1)

                if not _valid_branch_name(branch):
                    return False

                section = f"branch:{branch}"
                continue

            # Reject unknown sections, including includes.
            return False

        if section is None:
            return False

        match = SETTING_PATTERN.fullmatch(line)

        if match is None:
            return False

        key = match.group(1).lower()
        value = match.group(2)

        identity = (section, key)

        if identity in seen_settings:
            return False

        seen_settings.add(identity)

        if section == "core":

            permitted_values = CORE_SETTINGS.get(key)

            if permitted_values is None:
                return False

            if value not in permitted_values:
                return False

            core_keys.add(key)
            continue

        if section == "remote":
            if not _validate_remote_setting(
                key,
                value,
            ):
                return False

            continue

        if section.startswith("branch:"):

            if branch is None:
                return False

            if not _validate_branch_setting(
                branch,
                key,
                value,
            ):
                return False

            continue

        return False

    return REQUIRED_CORE_SETTINGS.issubset(
        core_keys
    )


def _read_git_config(config_path: Path) -> str:
    """Read a bounded regular Git configuration file."""

    metadata = config_path.lstat()

    if _is_unsafe_metadata(metadata):
        raise ValueError(
            "Unsafe Git configuration path."
        )

    if not stat.S_ISREG(metadata.st_mode):
        raise ValueError(
            "Git configuration must be a regular file."
        )

    if metadata.st_nlink != 1:
        raise ValueError(
            "Linked configuration files are unsupported."
        )

    if (
        metadata.st_size <= 0
        or metadata.st_size > MAX_GIT_CONFIG_BYTES
    ):
        raise ValueError(
            "Invalid Git configuration size."
        )

    if config_path.resolve(strict=True) != config_path:
        raise ValueError(
            "Non-canonical Git configuration path."
        )

    with config_path.open("rb") as file:
        content = file.read(
            MAX_GIT_CONFIG_BYTES + 1
        )

    if len(content) > MAX_GIT_CONFIG_BYTES:
        raise ValueError(
            "Git configuration exceeds size limit."
        )

    if len(content) != metadata.st_size:
        raise ValueError(
            "Git configuration changed during reading."
        )

    current = config_path.lstat()

    if (
        _is_unsafe_metadata(current)
        or not stat.S_ISREG(current.st_mode)
        or current.st_nlink != 1
        or current.st_dev != metadata.st_dev
        or current.st_ino != metadata.st_ino
        or current.st_size != metadata.st_size
        or current.st_mtime_ns != metadata.st_mtime_ns
    ):
        raise ValueError(
            "Git configuration identity changed."
        )

    return content.decode("ascii", errors="strict")


class GitRepositoryVerifier:
    """Read-only verifier for supported local Git metadata."""

    def verify(
        self,
        project_root: Path,
        git_executable: Path,
    ) -> bool:
        """Return True only for supported repository metadata."""

        try:
            if not isinstance(project_root, Path):
                return False

            if not isinstance(git_executable, Path):
                return False

            if not project_root.is_absolute():
                return False

            if not git_executable.is_absolute():
                return False

            root = canonicalize_root(project_root)

            if str(root) != str(project_root):
                return False

            repository = discover_repo(root)

            if repository.repository_status != "detected":
                return False

            git_directory = root / ".git"

            canonical_git_directory = canonicalize_root(
                git_directory
            )

            if str(canonical_git_directory) != str(
                git_directory
            ):
                return False

            # Unsupported Git metadata layouts.
            unsupported_paths = (
                git_directory / "commondir",
                git_directory / "config.worktree",
                git_directory / "objects"
                / "info" / "alternates",
                git_directory / "objects"
                / "info" / "http-alternates",
            )

            for path in unsupported_paths:

                current = git_directory

                relative = path.relative_to(
                    git_directory
                )

                for part in relative.parts:
                    current = current / part

                    try:
                        metadata = current.lstat()

                    except FileNotFoundError:
                        break

                    if _is_unsafe_metadata(metadata):
                        return False

                    if current == path:
                        return False

                    if not stat.S_ISDIR(
                        metadata.st_mode
                    ):
                        return False

            config_path = git_directory / "config"

            text = _read_git_config(config_path)

            if not _validate_config_text(text):
                return False

            return True

        except (
            ContextError,
            OSError,
            ValueError,
            RuntimeError,
            UnicodeError,
        ):
            return False