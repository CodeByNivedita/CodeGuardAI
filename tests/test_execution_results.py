import time

import pytest

from pydantic import ValidationError

from codeguard.execution.capture import BoundedCapture
from codeguard.execution.output import MAX_OUTPUT_BYTES

from codeguard.execution.results import (
    denied_result,
    invalid_input_result,
    failed_result,
    timeout_result,
    inconclusive_result,
    completed_result,
)

from codeguard.schemas.results import ExecutionResult


ACTION_ID = "test_action_001"


@pytest.mark.parametrize(
    ("factory", "status"),
    [
        (denied_result, "DENIED"),
        (invalid_input_result, "INVALID_INPUT"),
        (failed_result, "FAILED"),
        (timeout_result, "TIMEOUT"),
        (inconclusive_result, "INCONCLUSIVE"),
    ],
)
def test_result_factory(factory, status):
    result = factory(
        ACTION_ID,
        time.monotonic_ns(),
    )

    assert isinstance(result, ExecutionResult)
    assert result.action_id == ACTION_ID
    assert result.status == status
    assert result.exit_code is None
    assert result.stdout == ""
    assert result.stderr
    assert result.duration_ms >= 0
    assert result.timed_out is (status == "TIMEOUT")


def test_success_result():
    stdout = BoundedCapture()
    stderr = BoundedCapture()

    stdout.append(b"develop")

    result = completed_result(
        ACTION_ID,
        time.monotonic_ns(),
        0,
        stdout,
        stderr,
    )

    assert result.status == "SUCCESS"
    assert result.exit_code == 0
    assert result.stdout == "develop"
    assert result.stderr == ""
    assert result.timed_out is False


@pytest.mark.parametrize(
    "exit_code",
    [1, 2, 3, 127, 128, 255, -1, -9],
)
def test_nonzero_exit_code(exit_code):
    stdout = BoundedCapture()
    stderr = BoundedCapture()

    stderr.append(b"Git operation failed")

    result = completed_result(
        ACTION_ID,
        time.monotonic_ns(),
        exit_code,
        stdout,
        stderr,
    )

    assert result.status == "FAILED"
    assert result.exit_code == exit_code
    assert result.stderr == "Git operation failed"
    assert result.timed_out is False


def test_empty_success_output():
    result = completed_result(
        ACTION_ID,
        time.monotonic_ns(),
        0,
        BoundedCapture(),
        BoundedCapture(),
    )

    assert result.status == "SUCCESS"
    assert result.stdout == ""
    assert result.stderr == ""


def test_stdout_redaction():
    stdout = BoundedCapture()

    stdout.append(b"password=synthetic123")

    result = completed_result(
        ACTION_ID,
        time.monotonic_ns(),
        0,
        stdout,
        BoundedCapture(),
    )

    assert "synthetic123" not in result.stdout
    assert "[REDACTED]" in result.stdout


def test_stderr_redaction():
    stderr = BoundedCapture()

    stderr.append(b"token=synthetic123")

    result = completed_result(
        ACTION_ID,
        time.monotonic_ns(),
        1,
        BoundedCapture(),
        stderr,
    )

    assert "synthetic123" not in result.stderr
    assert "[REDACTED]" in result.stderr


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_capture_failure_is_inconclusive(stream):
    stdout = BoundedCapture()
    stderr = BoundedCapture()

    if stream == "stdout":
        stdout.mark_failed()
    else:
        stderr.mark_failed()

    result = completed_result(
        ACTION_ID,
        time.monotonic_ns(),
        0,
        stdout,
        stderr,
    )

    assert result.status == "INCONCLUSIVE"
    assert result.exit_code is None
    assert result.stdout == ""


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_truncation_is_inconclusive(stream):
    stdout = BoundedCapture()
    stderr = BoundedCapture()

    data = b"A" * (MAX_OUTPUT_BYTES + 1)

    if stream == "stdout":
        stdout.append(data)
    else:
        stderr.append(data)

    result = completed_result(
        ACTION_ID,
        time.monotonic_ns(),
        0,
        stdout,
        stderr,
    )

    assert result.status == "INCONCLUSIVE"
    assert result.exit_code is None


@pytest.mark.parametrize(
    "exit_code",
    [None, True, False, "0", 1.5, [], {}],
)
def test_invalid_exit_code(exit_code):
    with pytest.raises(TypeError):
        completed_result(
            ACTION_ID,
            time.monotonic_ns(),
            exit_code,
            BoundedCapture(),
            BoundedCapture(),
        )


@pytest.mark.parametrize(
    "capture",
    [None, "output", b"output", 123, True, [], {}],
)
def test_invalid_stdout_capture(capture):
    with pytest.raises(TypeError):
        completed_result(
            ACTION_ID,
            time.monotonic_ns(),
            0,
            capture,
            BoundedCapture(),
        )


@pytest.mark.parametrize(
    "capture",
    [None, "error", b"error", 123, True, [], {}],
)
def test_invalid_stderr_capture(capture):
    with pytest.raises(TypeError):
        completed_result(
            ACTION_ID,
            time.monotonic_ns(),
            0,
            BoundedCapture(),
            capture,
        )


@pytest.mark.parametrize(
    "started_ns",
    [-1, None, True, False, "123", 1.5],
)
def test_invalid_start_time(started_ns):
    with pytest.raises(ValueError):
        failed_result(ACTION_ID, started_ns)


def test_future_start_time():
    future = time.monotonic_ns() + 10_000_000_000

    with pytest.raises(ValueError):
        failed_result(ACTION_ID, future)


def test_duration_calculation(monkeypatch):
    monkeypatch.setattr(
        "codeguard.execution.results.time.monotonic_ns",
        lambda: 2_500_000_000,
    )

    result = denied_result(
        ACTION_ID,
        1_000_000_000,
    )

    assert result.duration_ms == 1500


@pytest.mark.parametrize(
    "action_id",
    ["", "invalid id", "../test", "A" * 65],
)
def test_invalid_action_id(action_id):
    with pytest.raises(ValidationError):
        denied_result(
            action_id,
            time.monotonic_ns(),
        )


def test_result_immutability():
    result = denied_result(
        ACTION_ID,
        time.monotonic_ns(),
    )

    with pytest.raises(ValidationError):
        result.status = "SUCCESS"


def test_terminal_sanitization():
    stdout = BoundedCapture()
    stderr = BoundedCapture()

    stdout.append(b"\x1b[31mHello\x1b[0m")
    stderr.append(b"\x00Warning\x07")

    result = completed_result(
        ACTION_ID,
        time.monotonic_ns(),
        0,
        stdout,
        stderr,
    )

    assert "\x1b" not in result.stdout
    assert "\x00" not in result.stderr
    assert "\x07" not in result.stderr