"""Trusted argument construction for read-only Git operations."""

from pathlib import Path

from codeguard.schemas.actions import ResolvedAction
from codeguard.schemas.context import ProjectContext

from codeguard.security.config import (
    SafetyConfig,
    validate_policy_config,
)

from codeguard.security.registry import (
    validate_resolved_action,
)


class AdapterError(ValueError):
    """Raised when trusted Git arguments cannot be constructed."""


def build_git_argv(
    action: ResolvedAction,
    context: ProjectContext,
    config: SafetyConfig,
) -> tuple[str, ...]:
    """Construct arguments for registered read-only operations."""

    try:
        validated_config = validate_policy_config(config)

        validate_resolved_action(
            action,
            context,
        )

        if action.adapter_id != "git_readonly":
            raise AdapterError(
                "Unsupported execution adapter."
            )

        if action.operation not in (
            validated_config.allowed_operations
        ):
            raise AdapterError(
                "Operation is not permitted."
            )

        if action.canonical_scope not in (
            validated_config.trusted_roots
        ):
            raise AdapterError(
                "Untrusted execution scope."
            )

        if action.canonical_scope != context.canonical_root:
            raise AdapterError(
                "Execution scope mismatch."
            )

        executable = (
            validated_config.trusted_git_executable
        )

        digest = validated_config.trusted_git_sha256

        if executable is None or digest is None:
            raise AdapterError(
                "Trusted Git identity is missing."
            )

        executable_path = Path(executable)

        if not executable_path.is_absolute():
            raise AdapterError(
                "Absolute Git executable required."
            )

        if action.operation == "git_status":
            arguments = ("status",)

        elif action.operation == "current_branch":
            arguments = ("branch", "--show-current")

        else:
            raise AdapterError(
                "Unsupported Git operation."
            )

        if action.arguments != arguments:
            raise AdapterError(
                "Git argument mismatch."
            )

        return (
            executable,
            *arguments,
        )

    except AdapterError:
        raise

    except Exception as exc:
        raise AdapterError(
            "Trusted argument construction failed."
        ) from exc