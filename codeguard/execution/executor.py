"""Trusted execution dispatcher for authorized Git operations."""

import os
import subprocess
import time
from pydantic import ValidationError

from codeguard.schemas.actions import ResolvedAction
from codeguard.schemas.context import ProjectContext
from codeguard.schemas.results import (
    ExecutionPermit,
    ExecutionResult,
)

from codeguard.security.config import (
    PolicyConfigError,
    SafetyConfig,
    validate_policy_config,
)

from codeguard.security.permits import (
    PermitError,
    PermitService,
)

from codeguard.execution.runtime_guard import RuntimeChanged, RuntimeWatch, verify_checkout

from codeguard.execution.adapter import (
    AdapterError,
    build_git_argv,
)

from codeguard.execution.binding import (
    BindingError,
    verify_dispatch_binding,
)

from codeguard.execution.dependencies import (
    DependencyError,
    authorize_dependencies,
    validate_dependency_manifest,
)

from codeguard.execution.git_runtime import (
    GitRuntimeError,
    build_runtime_environment,
)

from codeguard.execution.integrity import (
    DispatchIntegrity,
    IntegrityError,
)

from codeguard.execution.metadata import (
    MetadataError,
    verify_dispatch_metadata,
)

from codeguard.execution.results import (
    denied_result,
    failed_result,
    inconclusive_result,
    invalid_input_result,
    timeout_result,
)

from codeguard.execution.runner import (
    DEFAULT_TIMEOUT_SECONDS,
    supervise_process,
    validate_timeout,
)

from codeguard.execution.windows_job import (
    JobError,
    WindowsJob,
)

from codeguard.execution.windows_launch import (
    CREATE_SUSPENDED,
    LaunchError,
    LaunchTimeoutError,
    _start_contained_process,
)


class ExecutorError(RuntimeError):
    """Raised when executor initialization fails."""


class ExecutionEngine:
    """Dispatch registered operations through trusted controls."""

    def __init__(
        self,
        config: SafetyConfig,
        permit_service: PermitService,
        dependency_manifest: dict[str, str],
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:

        try:
            if type(permit_service) is not PermitService:
                raise ExecutorError(
                    "Trusted permit service required."
                )

            self._config = validate_policy_config(
                config
            )

            self._permit_service = permit_service

            self._dependencies = (
                validate_dependency_manifest(
                    dependency_manifest
                )
            )

            self._timeout = validate_timeout(timeout)

        except ExecutorError:
            raise

        except Exception as exc:
            raise ExecutorError(
                "Executor initialization failed."
            ) from exc

    @staticmethod
    def _safe_action_id(
        action: ResolvedAction,
    ) -> str:
        """Return a schema-compatible action identifier."""

        try:
            if type(action) is not ResolvedAction:
                return "invalid_action"

            validated = ResolvedAction.model_validate(
                dict(vars(action)),
                strict=True,
            )

            return validated.action_id

        except Exception:
            return "invalid_action"

    def execute(
        self,
        action: ResolvedAction,
        context: ProjectContext,
        permit: ExecutionPermit,
    ) -> ExecutionResult:
        """Execute an authorized read-only operation."""

        started_ns = time.monotonic_ns()

        deadline_ns = (
            started_ns
            + int(self._timeout * 1_000_000_000)
        )

        action_id = self._safe_action_id(action)

        if (
            type(action) is not ResolvedAction
            or type(context) is not ProjectContext
            or type(permit) is not ExecutionPermit
        ):
            return invalid_input_result(
                action_id,
                started_ns,
            )

        try:
            config = validate_policy_config(
                self._config
            )

            # Reject malformed fields before pydantic can normalize them.
            verify_dispatch_binding(action, context, permit, config)
            # Freeze the inputs used for argv construction and consumption.
            action = ResolvedAction.model_validate(dict(vars(action)), strict=True)
            permit = ExecutionPermit.model_validate(dict(vars(permit)), strict=True)
            context = ProjectContext.model_validate(dict(vars(context)), strict=True).model_copy(deep=True)
            action_id = action.action_id

            # Independently validate action and permit bindings.
            verify_dispatch_binding(
                action,
                context,
                permit,
                config,
            )

            # Construct arguments through the trusted adapter.
            argv = build_git_argv(
                action,
                context,
                config,
            )

            # Unsupported platforms fail closed.
            if os.name != "nt":
                return denied_result(
                    action_id,
                    started_ns,
                )

            # Acquire protected filesystem handles.
            with DispatchIntegrity(
                config,
                action.canonical_scope,
            ) as integrity:

                watch = RuntimeWatch(integrity)
                # Verify policy-bound runtime dependencies.
                authorize_dependencies(
                    integrity,
                    config,
                    dict(self._dependencies),
                )

                # Verify supported Git repository metadata.
                verify_dispatch_metadata(
                    integrity.root,
                    integrity.executable,
                )

                # Construct sanitized subprocess environment.
                environment = build_runtime_environment(
                    action.canonical_scope,
                    config,
                )

                try:
                    verify_checkout(integrity, deadline_ns)
                except TimeoutError:
                    return timeout_result(action_id, started_ns)
                watch.check()

                # Prevent launching after deadline expiration.
                if time.monotonic_ns() >= deadline_ns:
                    return timeout_result(
                        action_id,
                        started_ns,
                    )

                # Establish Windows process containment.
                job = WindowsJob()

                try:
                    # Mandatory fresh authorization and
                    # atomic single-use permit consumption.
                    self._permit_service.consume_permit(
                        permit,
                        action,
                        context,
                    )

                    # Recheck the deadline after authorization.
                    if time.monotonic_ns() >= deadline_ns:
                        job.close()

                        return timeout_result(
                            action_id,
                            started_ns,
                        )

                    watch.check()
                    # Create the process suspended.
                    process = subprocess.Popen(
                        argv,
                        executable=str(
                            integrity.executable
                        ),
                        cwd=str(integrity.root),
                        env=environment,
                        shell=False,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=False,
                        bufsize=0,
                        close_fds=True,
                        creationflags=(
                            CREATE_SUSPENDED
                            | subprocess.CREATE_NO_WINDOW
                        ),
                    )

                except BaseException:
                    job.close()
                    raise

                # Assign the suspended process to the job,
                # establish readers and verify the deadline.
                managed_process = (
                    _start_contained_process(
                        process,
                        job,
                        deadline_ns=deadline_ns,
                        verify_inputs=watch.check,
                    )
                )

                # Supervise execution and collect results.
                result = supervise_process(
                    process=managed_process,
                    action_id=action_id,
                    started_ns=started_ns,
                    timeout=self._timeout,
                )

                watch.check()
                return result

        except RuntimeChanged:
            return inconclusive_result(action_id, started_ns)

        except (
            PolicyConfigError,
            ValidationError,
            PermitError,
            BindingError,
            AdapterError,
            IntegrityError,
            MetadataError,
            DependencyError,
            GitRuntimeError,
        ):
            return denied_result(
                action_id,
                started_ns,
            )

        except LaunchTimeoutError:
            return timeout_result(
                action_id,
                started_ns,
            )

        except (
            JobError,
            LaunchError,
        ):
            return inconclusive_result(
                action_id,
                started_ns,
            )

        except (OSError, subprocess.SubprocessError):
            return failed_result(
                action_id,
                started_ns,
            )

        except Exception:
            return inconclusive_result(
                action_id,
                started_ns,
            )
