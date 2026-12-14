"""Bounded process supervision for trusted execution."""

import math
import time

from typing import Protocol

from codeguard.execution.capture import BoundedCapture

from codeguard.execution.results import (
    completed_result,
    failed_result,
    inconclusive_result,
    timeout_result,
)

from codeguard.schemas.results import ExecutionResult


DEFAULT_TIMEOUT_SECONDS = 10.0
MAX_TIMEOUT_SECONDS = 30.0
CLEANUP_TIMEOUT_SECONDS = 3.0


class ProcessControlError(RuntimeError):
    """Raised when process supervision cannot be established."""


class ManagedProcess(Protocol):
    """Internal interface for a trusted process-tree controller."""

    stdout: BoundedCapture
    stderr: BoundedCapture

    def wait(self, timeout: float) -> int | None:
        """Return exit code or None when the deadline expires."""
        ...

    def terminate_tree(self, timeout: float) -> bool:
        """Terminate the complete process tree and verify cleanup."""
        ...

    def finish_capture(self, timeout: float) -> bool:
        """Wait for both output readers to finish."""
        ...

    def close(self) -> None:
        """Release operating system resources."""
        ...


def validate_timeout(timeout: float) -> float:
    """Reject invalid or excessive execution deadlines."""

    if type(timeout) not in (int, float):
        raise ProcessControlError(
            "Invalid timeout type."
        )

    if not 0 < timeout <= MAX_TIMEOUT_SECONDS:
        raise ProcessControlError(
            "Timeout outside permitted range."
        )

    if not math.isfinite(timeout):
        raise ProcessControlError(
            "Timeout must be finite."
        )

    return float(timeout)


def _cleanup(process: ManagedProcess) -> bool:
    """Attempt bounded process-tree cleanup."""

    try:
        return (
            process.terminate_tree(
                CLEANUP_TIMEOUT_SECONDS
            )
            is True
        )

    except Exception:
        return False


def _finish_capture(process: ManagedProcess) -> bool:
    """Confirm output collection has finished."""

    try:
        return (
            process.finish_capture(
                CLEANUP_TIMEOUT_SECONDS
            )
            is True
        )

    except Exception:
        return False


def supervise_process(
    process: ManagedProcess,
    action_id: str,
    started_ns: int,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> ExecutionResult:
    """Supervise an already authorized, contained process."""

    result = None

    try:
        limit = validate_timeout(timeout)

        elapsed = (
            time.monotonic_ns() - started_ns
        ) / 1_000_000_000

        remaining = limit - elapsed

        if remaining <= 0:
            exit_code = None
        else:
            exit_code = process.wait(remaining)

        # Always confirm that no descendants remain.
        cleaned = _cleanup(process)
        captured = _finish_capture(process)

        if not cleaned or not captured:
            result = inconclusive_result(
                action_id,
                started_ns,
            )

        elif exit_code is None:
            result = timeout_result(
                action_id,
                started_ns,
            )

        elif type(exit_code) is not int:
            result = inconclusive_result(
                action_id,
                started_ns,
            )

        else:
            result = completed_result(
                action_id=action_id,
                started_ns=started_ns,
                exit_code=exit_code,
                stdout=process.stdout,
                stderr=process.stderr,
            )

    except Exception:
        cleaned = _cleanup(process)
        captured = _finish_capture(process)

        if cleaned and captured:
            result = failed_result(
                action_id,
                started_ns,
            )
        else:
            result = inconclusive_result(
                action_id,
                started_ns,
            )

    except BaseException:
        _cleanup(process)
        _finish_capture(process)
        raise

    finally:
        try:
            process.close()

        except Exception:
            result = inconclusive_result(
                action_id,
                started_ns,
            )

    return result