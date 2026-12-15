"""Consistent execution result construction."""

import time

from codeguard.schemas.results import ExecutionResult

from codeguard.execution.capture import BoundedCapture


def _duration_ms(started_ns: int) -> int:
    """Calculate elapsed time using a monotonic clock."""

    if type(started_ns) is not int or started_ns < 0:
        raise ValueError("Invalid execution start time.")

    elapsed = time.monotonic_ns() - started_ns

    if elapsed < 0:
        raise ValueError("Execution start time is in the future.")

    return elapsed // 1_000_000


def denied_result(
    action_id: str,
    started_ns: int,
) -> ExecutionResult:
    """Return a policy denial without a process exit code."""

    return ExecutionResult(
        action_id=action_id,
        exit_code=None,
        stdout="",
        stderr="Execution denied by security policy.",
        duration_ms=_duration_ms(started_ns),
        timed_out=False,
        status="DENIED",
    )


def invalid_input_result(
    action_id: str,
    started_ns: int,
) -> ExecutionResult:
    """Return an invalid input result."""

    return ExecutionResult(
        action_id=action_id,
        exit_code=None,
        stdout="",
        stderr="Invalid execution request.",
        duration_ms=_duration_ms(started_ns),
        timed_out=False,
        status="INVALID_INPUT",
    )


def failed_result(
    action_id: str,
    started_ns: int,
) -> ExecutionResult:
    """Return a failure without exposing internal exceptions."""

    return ExecutionResult(
        action_id=action_id,
        exit_code=None,
        stdout="",
        stderr="Execution could not be completed.",
        duration_ms=_duration_ms(started_ns),
        timed_out=False,
        status="FAILED",
    )


def timeout_result(
    action_id: str,
    started_ns: int,
) -> ExecutionResult:
    """Return a timeout after confirmed process cleanup."""

    return ExecutionResult(
        action_id=action_id,
        exit_code=None,
        stdout="",
        stderr="Execution timed out.",
        duration_ms=_duration_ms(started_ns),
        timed_out=True,
        status="TIMEOUT",
    )


def inconclusive_result(
    action_id: str,
    started_ns: int,
) -> ExecutionResult:
    """Return a result when completion cannot be verified."""

    return ExecutionResult(
        action_id=action_id,
        exit_code=None,
        stdout="",
        stderr="Execution outcome could not be verified.",
        duration_ms=_duration_ms(started_ns),
        timed_out=False,
        status="INCONCLUSIVE",
    )


def completed_result(
    action_id: str,
    started_ns: int,
    exit_code: int,
    stdout: BoundedCapture,
    stderr: BoundedCapture,
) -> ExecutionResult:
    """Build a result after process and reader completion."""

    if type(exit_code) is not int:
        raise TypeError("Invalid process exit code.")

    if (
        type(stdout) is not BoundedCapture
        or type(stderr) is not BoundedCapture
    ):
        raise TypeError("Invalid output capture.")

    if (
        stdout.failed
        or stderr.failed
        or stdout.truncated
        or stderr.truncated
    ):
        return inconclusive_result(
            action_id,
            started_ns,
        )

    return ExecutionResult(
        action_id=action_id,
        exit_code=exit_code,
        stdout=stdout.sanitized_text(),
        stderr=stderr.sanitized_text(),
        duration_ms=_duration_ms(started_ns),
        timed_out=False,
        status="SUCCESS" if exit_code == 0 else "FAILED",
    )