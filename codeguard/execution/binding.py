"""Verify execution configuration and permit bindings."""

import hmac

from codeguard.schemas.actions import ResolvedAction
from codeguard.schemas.context import ProjectContext
from codeguard.schemas.results import ExecutionPermit

from codeguard.security.config import (
    SafetyConfig,
    compute_policy_hash,
    validate_policy_config,
)

from codeguard.security.registry import (
    validate_resolved_action,
)


class BindingError(ValueError):
    """Raised when execution bindings cannot be verified."""


def verify_dispatch_binding(
    action: ResolvedAction,
    context: ProjectContext,
    permit: ExecutionPermit,
    config: SafetyConfig,
) -> None:
    """Verify action, scope and configuration consistency."""

    try:
        if type(permit) is not ExecutionPermit:
            raise BindingError(
                "Invalid execution permit type."
            )

        fields = vars(permit)

        if set(fields) != set(ExecutionPermit.model_fields):
            raise BindingError(
                "Unexpected execution permit fields."
            )

        if type(permit.schema_version) is not int:
            raise BindingError(
                "Invalid permit schema version."
            )

        validated_permit = ExecutionPermit.model_validate(
            dict(fields),
            strict=True,
        )

        validated_config = validate_policy_config(config)

        validate_resolved_action(
            action,
            context,
        )

        if validated_permit.snapshot_hash is not None:
            raise BindingError(
                "Snapshot permits are unsupported."
            )

        if action.operation not in (
            validated_config.allowed_operations
        ):
            raise BindingError(
                "Operation is not authorized."
            )

        if action.canonical_scope not in (
            validated_config.trusted_roots
        ):
            raise BindingError(
                "Untrusted project scope."
            )

        if validated_permit.canonical_scope != (
            action.canonical_scope
        ):
            raise BindingError(
                "Permit scope mismatch."
            )

        if context.canonical_root != action.canonical_scope:
            raise BindingError(
                "Context scope mismatch."
            )

        if not hmac.compare_digest(
            validated_permit.action_digest,
            action.action_digest,
        ):
            raise BindingError(
                "Permit action digest mismatch."
            )

        current_policy_hash = compute_policy_hash(
            validated_config
        )

        if not hmac.compare_digest(
            validated_permit.policy_hash,
            current_policy_hash,
        ):
            raise BindingError(
                "Execution policy mismatch."
            )

        if (
            validated_config.trusted_git_executable is None
            or validated_config.trusted_git_sha256 is None
        ):
            raise BindingError(
                "Trusted Git identity is missing."
            )

    except BindingError:
        raise

    except Exception as exc:
        raise BindingError(
            "Dispatch binding verification failed."
        ) from exc