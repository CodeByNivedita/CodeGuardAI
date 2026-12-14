"""Memory-bounded subprocess output capture."""

import threading

from codeguard.execution.output import (
    MAX_OUTPUT_BYTES,
    sanitize_output,
)


READ_CHUNK_BYTES = 8192


class BoundedCapture:
    """Capture subprocess output within a fixed byte limit."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._truncated = False
        self._failed = False
        self._lock = threading.Lock()

    @property
    def truncated(self) -> bool:
        """Return whether the capture limit was exceeded."""

        with self._lock:
            return self._truncated

    @property
    def failed(self) -> bool:
        """Return whether output collection failed."""

        with self._lock:
            return self._failed

    @property
    def captured_bytes(self) -> int:
        """Return the number of retained bytes."""

        with self._lock:
            return len(self._buffer)

    def append(self, data: bytes) -> None:
        """Append bytes without exceeding the capture limit."""

        if type(data) is not bytes:
            raise TypeError(
                "Captured output must be bytes."
            )

        with self._lock:

            if self._failed or self._truncated:
                return

            remaining = (
                MAX_OUTPUT_BYTES - len(self._buffer)
            )

            if len(data) > remaining:
                self._truncated = True

                # Discard incomplete sensitive output.
                self._buffer.clear()
                return

            self._buffer.extend(data)

    def mark_failed(self) -> None:
        """Discard output after a collection failure."""

        with self._lock:
            self._failed = True
            self._buffer.clear()

    def sanitized_text(self) -> str:
        """Return sanitized output without exposing raw bytes."""

        with self._lock:

            if self._failed:
                return "[OUTPUT UNAVAILABLE]"

            return sanitize_output(
                bytes(self._buffer),
                truncated=self._truncated,
            )