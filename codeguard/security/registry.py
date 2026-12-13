import hashlib
import json
import os
from types import MappingProxyType

from pydantic import TypeAdapter, ValidationError

from codeguard.core.context import (
    ContextError,
    canonicalize_root,
    discover_repo,
)

from codeguard.schemas.actions import (
    ActionRequest,
    CurrentBranchParameters,
    CurrentBranchPostcondition,
    CurrentBranchRequest,
    GitStatusParameters,
    GitStatusPostcondition,
    GitStatusRequest,
    ResolvedAction,
)

from codeguard.schemas.context import ProjectContext


class RegistryError(ValueError):
    """Raised when an action cannot be safely resolved."""


# Trusted operation definitions.
# Arguments exclude the executable path.
_OPERATION_ARGUMENTS = MappingProxyType(
    {
        "git_status": ("status",),
        "current_branch": ("branch", "--show-current"),
    }
)

_ADAPTER_ID = "git_readonly"

_REQUEST_ADAPTER = TypeAdapter(ActionRequest)


def parse_supported_argv(
    argv: tuple[str, ...] | list[str],
    action_id: str,
) -> ActionRequest:
    """Convert exact supported arguments into typed requests."""

    if type(argv) not in (tuple, list):
        raise RegistryError(
            "Arguments must be a tuple or list."
        )

    if len(argv) not in (2, 3):
        raise RegistryError(
            "Unsupported argument count."
        )

    if any(
        type(argument) is not str
        or not argument
        or len(argument) > 128
        for argument in argv
    ):
        raise RegistryError(
            "Invalid command argument."
        )

    arguments = tuple(argv)

    try:
        if arguments == ("git", "status"):
            return GitStatusRequest(
                action_id=action_id,
                operation="git_status",
                parameters=GitStatusParameters(),
            )

        if arguments == (
            "git",
            "branch",
            "--show-current",
        ):
            return CurrentBranchRequest(
                action_id=action_id,
                operation="current_branch",
                parameters=CurrentBranchParameters(),
            )

    except ValidationError as exc:
        raise RegistryError(
            "Invalid action identifier."
        ) from exc

    raise RegistryError(
        "Unsupported command or arguments."
    )


def _validate_request(
    request: ActionRequest,
) -> ActionRequest:
    """Independently validate an existing request."""

    if type(request) is GitStatusRequest:
        parameter_type = GitStatusParameters
        postcondition_type = GitStatusPostcondition
        expected_operation = "git_status"

    elif type(request) is CurrentBranchRequest:
        parameter_type = CurrentBranchParameters
        postcondition_type = CurrentBranchPostcondition
        expected_operation = "current_branch"

    else:
        raise RegistryError(
            "Unsupported request type."
        )

    try:
        fields = vars(request)

        if set(fields) != {
            "schema_version",
            "action_id",
            "operation",
            "parameters",
            "expected_postcondition",
        }:
            raise RegistryError(
                "Unexpected request fields."
            )

        if (
            type(request.schema_version) is not int
            or request.schema_version != 1
        ):
            raise RegistryError(
                "Unsupported schema version."
            )

        if (
            type(request.operation) is not str
            or request.operation != expected_operation
        ):
            raise RegistryError(
                "Request operation mismatch."
            )

        if type(request.action_id) is not str:
            raise RegistryError(
                "Invalid action identifier."
            )

        if type(request.parameters) is not parameter_type:
            raise RegistryError(
                "Invalid parameter model."
            )

        if vars(request.parameters):
            raise RegistryError(
                "Additional parameters are forbidden."
            )

        postcondition = request.expected_postcondition

        if type(postcondition) is not postcondition_type:
            raise RegistryError(
                "Invalid postcondition model."
            )

        if (
            set(vars(postcondition)) != {"kind"}
            or type(postcondition.kind) is not str
            or postcondition.kind != expected_operation
        ):
            raise RegistryError(
                "Invalid postcondition."
            )

        return _REQUEST_ADAPTER.validate_python(
            {
                "schema_version": request.schema_version,
                "action_id": request.action_id,
                "operation": request.operation,
                "parameters": {},
                "expected_postcondition": {
                    "kind": postcondition.kind,
                },
            },
            strict=True,
        )

    except (ValidationError, AttributeError) as exc:
        raise RegistryError(
            "Invalid action request."
        ) from exc


def _validate_context(
    context: ProjectContext,
) -> str:
    """Recheck canonical scope and repository metadata."""

    if type(context) is not ProjectContext:
        raise RegistryError(
            "Invalid project context."
        )

    try:
        if (
            type(context.schema_version) is not int
            or context.schema_version != 1
        ):
            raise RegistryError(
                "Unsupported context schema version."
            )

        if (
            type(context.canonical_root) is not str
            or not context.canonical_root
            or len(context.canonical_root) > 4096
        ):
            raise RegistryError(
                "Invalid project scope."
            )

        root = canonicalize_root(
            context.canonical_root
        )

        canonical_scope = str(root)

        if canonical_scope != context.canonical_root:
            raise RegistryError(
                "Non-canonical project scope."
            )

        expected_project_id = hashlib.sha256(
            os.path.normcase(
                canonical_scope
            ).encode("utf-8")
        ).hexdigest()

        if (
            type(context.project_id) is not str
            or context.project_id != expected_project_id
        ):
            raise RegistryError(
                "Project identity mismatch."
            )

        if context.git.repository_status != "detected":
            raise RegistryError(
                "Git repository unavailable."
            )

        repository = discover_repo(root)

        if repository.repository_status != "detected":
            raise RegistryError(
                "Repository validation failed."
            )

        return canonical_scope

    except (
        ContextError,
        AttributeError,
        OSError,
        UnicodeError,
    ) as exc:
        raise RegistryError(
            "Unable to validate project scope."
        ) from exc


def _compute_action_digest(
    action_id: str,
    operation: str,
    adapter_id: str,
    arguments: tuple[str, ...],
    canonical_scope: str,
) -> str:
    """Calculate a deterministic action identity."""

    payload = {
        "schema_version": 1,
        "action_id": action_id,
        "operation": operation,
        "adapter_id": adapter_id,
        "arguments": list(arguments),
        "canonical_scope": canonical_scope,
        "parameters": {},
        "expected_postcondition": {
            "kind": operation,
        },
    }

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()


def resolve(
    request: ActionRequest,
    context: ProjectContext,
) -> ResolvedAction:
    """Resolve a supported request using trusted mappings."""

    validated_request = _validate_request(request)

    operation = validated_request.operation

    arguments = _OPERATION_ARGUMENTS.get(operation)

    if arguments is None:
        raise RegistryError(
            "Operation is not registered."
        )

    canonical_scope = _validate_context(context)

    action_digest = _compute_action_digest(
        action_id=validated_request.action_id,
        operation=operation,
        adapter_id=_ADAPTER_ID,
        arguments=arguments,
        canonical_scope=canonical_scope,
    )

    return ResolvedAction(
        action_id=validated_request.action_id,
        operation=operation,
        adapter_id=_ADAPTER_ID,
        arguments=arguments,
        canonical_scope=canonical_scope,
        action_digest=action_digest,
    )


def validate_resolved_action(
    action: ResolvedAction,
    context: ProjectContext,
) -> None:
    """Reject altered or incorrectly resolved actions."""

    if type(action) is not ResolvedAction:
        raise RegistryError(
            "Invalid resolved action type."
        )

    try:
        fields = vars(action)

        if set(fields) != set(ResolvedAction.model_fields):
            raise RegistryError(
                "Unexpected resolved action fields."
            )

        if (
            type(action.schema_version) is not int
            or action.schema_version != 1
        ):
            raise RegistryError(
                "Invalid resolved schema version."
            )

        if type(action.operation) is not str:
            raise RegistryError(
                "Invalid operation type."
            )

        expected_arguments = _OPERATION_ARGUMENTS.get(
            action.operation
        )

        if expected_arguments is None:
            raise RegistryError(
                "Unregistered operation."
            )

        if (
            type(action.arguments) is not tuple
            or len(action.arguments) != len(expected_arguments)
            or any(
                type(argument) is not str
                or len(argument) > 128
                for argument in action.arguments
            )
            or action.arguments != expected_arguments
        ):
            raise RegistryError(
                "Argument template mismatch."
            )

        for value in (
            action.action_id,
            action.adapter_id,
            action.canonical_scope,
            action.action_digest,
        ):
            if type(value) is not str:
                raise RegistryError(
                    "Invalid resolved action field."
                )

        validated = ResolvedAction.model_validate(
            dict(fields),
            strict=True,
        )

        if validated.adapter_id != _ADAPTER_ID:
            raise RegistryError(
                "Untrusted adapter."
            )

        canonical_scope = _validate_context(context)

        if validated.canonical_scope != canonical_scope:
            raise RegistryError(
                "Action scope mismatch."
            )

        expected_digest = _compute_action_digest(
            action_id=validated.action_id,
            operation=validated.operation,
            adapter_id=_ADAPTER_ID,
            arguments=expected_arguments,
            canonical_scope=canonical_scope,
        )

        if validated.action_digest != expected_digest:
            raise RegistryError(
                "Action digest mismatch."
            )

    except (ValidationError, AttributeError) as exc:
        raise RegistryError(
            "Invalid resolved action."
        ) from exc