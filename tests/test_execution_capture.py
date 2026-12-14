from concurrent.futures import ThreadPoolExecutor

import pytest

from codeguard.execution.capture import (
    BoundedCapture,
    READ_CHUNK_BYTES,
)

from codeguard.execution.output import (
    MAX_OUTPUT_BYTES,
    REDACTED,
    TRUNCATED,
)


def test_initial_state():
    capture = BoundedCapture()

    assert capture.captured_bytes == 0
    assert capture.truncated is False
    assert capture.failed is False
    assert capture.sanitized_text() == ""


def test_normal_capture():
    capture = BoundedCapture()

    capture.append(b"On branch develop")

    assert capture.sanitized_text() == "On branch develop"
    assert capture.captured_bytes == 17


def test_multiple_chunks():
    capture = BoundedCapture()

    capture.append(b"Hello ")
    capture.append(b"World")

    assert capture.sanitized_text() == "Hello World"


def test_empty_chunk():
    capture = BoundedCapture()

    capture.append(b"")

    assert capture.captured_bytes == 0
    assert capture.truncated is False


def test_exact_limit():
    capture = BoundedCapture()

    capture.append(b"A" * MAX_OUTPUT_BYTES)

    assert capture.captured_bytes == MAX_OUTPUT_BYTES
    assert capture.truncated is False


def test_exceed_limit():
    capture = BoundedCapture()

    capture.append(b"A" * (MAX_OUTPUT_BYTES + 1))

    assert capture.truncated is True
    assert capture.captured_bytes == 0
    assert capture.sanitized_text() == REDACTED + TRUNCATED


def test_multiple_chunks_exceed_limit():
    capture = BoundedCapture()

    capture.append(b"A" * MAX_OUTPUT_BYTES)
    capture.append(b"B")

    assert capture.truncated is True
    assert capture.captured_bytes == 0


def test_ignore_after_truncation():
    capture = BoundedCapture()

    capture.append(b"A" * (MAX_OUTPUT_BYTES + 1))
    capture.append(b"sensitive-data")

    assert capture.captured_bytes == 0
    assert "sensitive-data" not in capture.sanitized_text()


def test_capture_failure():
    capture = BoundedCapture()

    capture.append(b"sensitive-data")
    capture.mark_failed()

    assert capture.failed is True
    assert capture.captured_bytes == 0
    assert capture.sanitized_text() == "[OUTPUT UNAVAILABLE]"


def test_ignore_after_failure():
    capture = BoundedCapture()

    capture.mark_failed()
    capture.append(b"additional-data")

    assert capture.captured_bytes == 0
    assert capture.failed is True


def test_repeated_failure():
    capture = BoundedCapture()

    capture.mark_failed()
    capture.mark_failed()

    assert capture.failed is True
    assert capture.captured_bytes == 0


def test_secret_redaction():
    capture = BoundedCapture()

    capture.append(b"password=synthetic123")

    assert "synthetic123" not in capture.sanitized_text()
    assert REDACTED in capture.sanitized_text()


def test_secret_split_across_chunks():
    capture = BoundedCapture()

    capture.append(b"pass")
    capture.append(b"word=synthetic123")

    assert "synthetic123" not in capture.sanitized_text()
    assert REDACTED in capture.sanitized_text()


def test_unicode_split_across_chunks():
    capture = BoundedCapture()

    data = "नमस्ते".encode("utf-8")

    capture.append(data[:2])
    capture.append(data[2:])

    assert capture.sanitized_text() == "नमस्ते"


def test_terminal_sanitization():
    capture = BoundedCapture()

    capture.append(b"\x1b[31mHello\x1b[0m")

    assert "\x1b" not in capture.sanitized_text()


def test_independent_streams():
    stdout = BoundedCapture()
    stderr = BoundedCapture()

    stdout.append(b"normal output")
    stderr.append(b"error output")

    assert stdout.sanitized_text() == "normal output"
    assert stderr.sanitized_text() == "error output"


def test_concurrent_capture():
    capture = BoundedCapture()

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(capture.append, [b"A"] * 1000))

    assert capture.captured_bytes == 1000
    assert capture.truncated is False


def test_concurrent_overflow():
    capture = BoundedCapture()

    chunks = [b"A" * READ_CHUNK_BYTES] * 100

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(capture.append, chunks))

    assert capture.truncated is True
    assert capture.captured_bytes == 0


def test_capture_remains_bounded():
    capture = BoundedCapture()

    for _ in range(10000):
        capture.append(b"A" * READ_CHUNK_BYTES)

        assert capture.captured_bytes <= MAX_OUTPUT_BYTES

    assert capture.truncated is True


@pytest.mark.parametrize(
    "data",
    [
        None,
        "string",
        123,
        True,
        bytearray(b"test"),
        [],
        {},
    ],
)
def test_invalid_input(data):
    capture = BoundedCapture()

    with pytest.raises(TypeError):
        capture.append(data)