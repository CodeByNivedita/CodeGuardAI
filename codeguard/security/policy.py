import hashlib
import hmac
import stat
import os

from pathlib import Path
from typing import Protocol

from codeguard.core.context import (
    canonicalize_root,
)

from codeguard.schemas.actions import ResolvedAction
from codeguard.schemas.context import ProjectContext
from codeguard.schemas.results import PolicyDecision

from codeguard.security.config import (
    SafetyConfig,
    compute_policy_hash,
    validate_policy_config,
)

from codeguard.security.registry import (
    RegistryError,
    validate_resolved_action,
)


INVALID_POLICY_HASH = hashlib.sha256(
    b"codeguard:invalid-policy:v1"
).hexdigest()

MAX_EXECUTABLE_BYTES = 256 * 1024 * 1024

HASH_CHUNK_SIZE = 65536


class RepositoryVerifier(Protocol):
    """Trusted repository safety verification interface."""

    def verify(
        self,
        project_root: Path,
        git_executable: Path,
    ) -> bool:
        ...


def _deny(
    rule_id: str,
    explanation: str,
    policy_hash: str = INVALID_POLICY_HASH,
) -> PolicyDecision:
    """Construct a policy denial."""

    return PolicyDecision(
        decision="DENY",
        rule_id=rule_id,
        explanation=explanation,
        policy_hash=policy_hash,
    )


def _allow(
    policy_hash: str,
) -> PolicyDecision:
    """Allow a verified read-only operation."""

    return PolicyDecision(
        decision="ALLOW",
        rule_id="CG-POL-ALLOW-001",
        explanation=(
            "Registered read-only operation passed "
            "all required policy checks."
        ),
        policy_hash=policy_hash,
    )


def _verify_git_executable(
    config: SafetyConfig,
) -> Path | None:
    """Check configured executable identity and integrity."""

    configured_path = config.trusted_git_executable
    expected_digest = config.trusted_git_sha256

    if configured_path is None or expected_digest is None:
        return None

    path = Path(configured_path)

    if not path.is_absolute():
        return None

    if path.drive.startswith("\\\\"):
        return None

    if ".." in path.parts:
        return None

    if path.name.lower() not in ("git", "git.exe"):
        return None

    parent = canonicalize_root(path.parent)

    if str(parent / path.name) != configured_path:
        return None

    metadata = path.lstat()

    if not stat.S_ISREG(metadata.st_mode):
        return None

    # Reject hard-linked executables.
    if metadata.st_nlink != 1:
        return None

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

    if attributes & reparse_flag:
        return None

    if metadata.st_size <= 0:
        return None

    if metadata.st_size > MAX_EXECUTABLE_BYTES:
        return None

    if str(path.resolve(strict=True)) != configured_path:
        return None

    # Project-controlled executables are unsupported.
    for trusted_root in config.trusted_roots:
        if path.is_relative_to(Path(trusted_root)):
            return None

    digest = hashlib.sha256()
    total_bytes = 0

    with path.open("rb") as executable:

        # Verify the actual opened file identity.
        opened_metadata = os.fstat(executable.fileno())

        if (
            not stat.S_ISREG(opened_metadata.st_mode)
            or opened_metadata.st_dev != metadata.st_dev
            or opened_metadata.st_ino != metadata.st_ino
            or opened_metadata.st_size != metadata.st_size
            or opened_metadata.st_mtime_ns != metadata.st_mtime_ns
            or opened_metadata.st_nlink != 1
        ):
            return None

        while True:
            chunk = executable.read(HASH_CHUNK_SIZE)

            if not chunk:
                break

            total_bytes += len(chunk)

            if total_bytes > MAX_EXECUTABLE_BYTES:
                return None

            digest.update(chunk)

        # Recheck the opened file after hashing.
        final_metadata = os.fstat(executable.fileno())

        if (
            not stat.S_ISREG(final_metadata.st_mode)
            or final_metadata.st_dev != metadata.st_dev
            or final_metadata.st_ino != metadata.st_ino
            or final_metadata.st_size != metadata.st_size
            or final_metadata.st_mtime_ns != metadata.st_mtime_ns
            or final_metadata.st_nlink != 1
        ):
            return None

    if total_bytes != metadata.st_size:
        return None

    # Recheck the filesystem path after closing the file.
    current_metadata = path.lstat()

    current_attributes = getattr(
        current_metadata,
        "st_file_attributes",
        0,
    )

    if (
        not stat.S_ISREG(current_metadata.st_mode)
        or current_attributes & reparse_flag
        or current_metadata.st_dev != metadata.st_dev
        or current_metadata.st_ino != metadata.st_ino
        or current_metadata.st_size != metadata.st_size
        or current_metadata.st_mtime_ns != metadata.st_mtime_ns
        or current_metadata.st_nlink != 1
    ):
        return None

    if not hmac.compare_digest(
        digest.hexdigest(),
        expected_digest,
    ):
        return None

    return path


class PolicyEngine:
    """Independent default-deny authorization engine."""

    def __init__(
        self,
        config: SafetyConfig,
        *,
        repository_verifier: RepositoryVerifier | None = None,
    ) -> None:
        self._config = config
        self._repository_verifier = repository_verifier

    def evaluate(
        self,
        action: ResolvedAction,
        context: ProjectContext,
    ) -> PolicyDecision:
        """Evaluate without executing the requested action."""

        policy_hash = INVALID_POLICY_HASH

        try:
            config = validate_policy_config(
                self._config
            )

            policy_hash = compute_policy_hash(
                config
            )

        except Exception:
            return _deny(
                "CG-POL-001",
                "Policy configuration is invalid.",
            )

        try:
            if config.default_decision != "DENY":
                return _deny(
                    "CG-POL-002",
                    "Default-deny policy is required.",
                    policy_hash,
                )

            if type(action) is not ResolvedAction:
                return _deny(
                    "CG-POL-003",
                    "Invalid resolved action.",
                    policy_hash,
                )

            if type(context) is not ProjectContext:
                return _deny(
                    "CG-POL-004",
                    "Invalid project context.",
                    policy_hash,
                )

            if (
                type(action.operation) is not str
                or action.operation not in config.allowed_operations
            ):
                return _deny(
                    "CG-POL-005",
                    "Operation is not authorized.",
                    policy_hash,
                )

            if not config.trusted_roots:
                return _deny(
                    "CG-POL-006",
                    "No trusted project roots configured.",
                    policy_hash,
                )

            if (
                type(context.canonical_root) is not str
                or type(action.canonical_scope) is not str
                or context.canonical_root not in config.trusted_roots
                or action.canonical_scope != context.canonical_root
            ):
                return _deny(
                    "CG-POL-007",
                    "Project scope is not authorized.",
                    policy_hash,
                )

            try:
                validate_resolved_action(
                    action,
                    context,
                )

            except RegistryError:
                return _deny(
                    "CG-POL-008",
                    "Action registry validation failed.",
                    policy_hash,
                )

            root = canonicalize_root(
                context.canonical_root
            )

            if str(root) != action.canonical_scope:
                return _deny(
                    "CG-POL-009",
                    "Canonical project scope changed.",
                    policy_hash,
                )

            if (
                config.trusted_git_executable is None
                or config.trusted_git_sha256 is None
            ):
                return _deny(
                    "CG-POL-010",
                    "Trusted Git identity is missing.",
                    policy_hash,
                )

            try:
                git_executable = _verify_git_executable(
                    config
                )

            except (OSError, ValueError, RuntimeError):
                return _deny(
                    "CG-POL-011",
                    "Git executable verification failed.",
                    policy_hash,
                )

            if git_executable is None:
                return _deny(
                    "CG-POL-011",
                    "Git executable is not trusted.",
                    policy_hash,
                )

            if self._repository_verifier is None:
                return _deny(
                    "CG-POL-012",
                    "Repository safety verifier unavailable.",
                    policy_hash,
                )

            try:
                repository_safe = (
                    self._repository_verifier.verify(
                        root,
                        git_executable,
                    )
                )

            except Exception:
                return _deny(
                    "CG-POL-013",
                    "Repository safety verification failed.",
                    policy_hash,
                )

            if repository_safe is not True:
                return _deny(
                    "CG-POL-014",
                    "Repository configuration is unsupported.",
                    policy_hash,
                )

            return _allow(policy_hash)

        except Exception:
            return _deny(
                "CG-POL-999",
                "Authorization could not be established.",
                policy_hash,
            )