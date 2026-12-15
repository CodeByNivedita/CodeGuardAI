"""Managed Git process and bounded output readers."""

import math
import subprocess
import threading
import time

from typing import BinaryIO

from codeguard.execution.capture import (
    BoundedCapture,
    READ_CHUNK_BYTES,
)

from codeguard.execution.windows_job import WindowsJob


class ProcessError(RuntimeError):
    """Raised when managed process control fails."""


class StreamReader:
    """Drain a subprocess stream into bounded memory."""

    def __init__(
        self,
        stream: BinaryIO,
        capture: BoundedCapture,
    ) -> None:

        self._stream = stream
        self._capture = capture

        self._started = False
        self._finished = threading.Event()

        self._thread = threading.Thread(
            target=self._read,
            daemon=True,
            name="codeguard-output-reader",
        )

    def _read(self) -> None:
        """Drain output without retaining unlimited data."""

        try:
            while True:
                chunk = self._stream.read(
                    READ_CHUNK_BYTES
                )

                if chunk == b"":
                    break

                if type(chunk) is not bytes:
                    raise ProcessError(
                        "Invalid subprocess output."
                    )

                self._capture.append(chunk)

        except Exception:
            self._capture.mark_failed()

        finally:
            try:
                self._stream.close()

            except Exception:
                self._capture.mark_failed()

            self._finished.set()

    def start(self) -> None:
        """Start the output reader once."""

        if self._started:
            raise ProcessError(
                "Output reader already started."
            )

        self._thread.start()
        self._started = True

    def finish(self, timeout: float) -> bool:
        """Wait for bounded reader completion."""

        if not self._started:
            return False

        if (
            type(timeout) not in (int, float)
            or not 0 <= timeout <= 30
            or not math.isfinite(timeout)
        ):
            raise ProcessError(
                "Invalid reader timeout."
            )

        self._thread.join(timeout)

        return (
            self._finished.is_set()
            and not self._thread.is_alive()
        )

    def close_unstarted(self) -> None:
        """Release a stream if its reader never started."""

        if not self._started:
            self._stream.close()


class GitProcess:
    """Manage a contained Git process and its output."""

    def __init__(
        self,
        process: subprocess.Popen[bytes],
        job: WindowsJob,
    ) -> None:

        if process.stdout is None:
            raise ProcessError(
                "Standard output pipe is unavailable."
            )

        if process.stderr is None:
            raise ProcessError(
                "Standard error pipe is unavailable."
            )

        self._process = process
        self._job = job
        self._closed = False
        self._readers_started = False

        self.stdout = BoundedCapture()
        self.stderr = BoundedCapture()

        self._stdout_reader = StreamReader(
            process.stdout,
            self.stdout,
        )

        self._stderr_reader = StreamReader(
            process.stderr,
            self.stderr,
        )

    def start_readers(self) -> None:
        """Start both readers before process execution."""

        if self._closed:
            raise ProcessError(
                "Process controller is closed."
            )

        if self._readers_started:
            raise ProcessError(
                "Output readers already started."
            )

        self._stdout_reader.start()
        self._stderr_reader.start()

        self._readers_started = True

    def wait(self, timeout: float) -> int | None:
        """Wait for the process within its execution deadline."""

        if self._closed:
            raise ProcessError(
                "Process controller is closed."
            )

        if not self._readers_started:
            raise ProcessError(
                "Output readers are not running."
            )

        if (
            type(timeout) not in (int, float)
            or not 0 < timeout <= 30
            or not math.isfinite(timeout)
        ):
            raise ProcessError(
                "Invalid process timeout."
            )

        try:
            return self._process.wait(
                timeout=timeout
            )

        except subprocess.TimeoutExpired:
            return None

    def terminate_tree(self, timeout: float) -> bool:
        """Terminate remaining processes and verify cleanup."""

        if self._closed:
            return False

        if (
            type(timeout) not in (int, float)
            or not 0 < timeout <= 30
            or not math.isfinite(timeout)
        ):
            raise ProcessError(
                "Invalid cleanup timeout."
            )

        deadline = time.monotonic() + timeout

        try:
            if not self._job.terminate_tree(timeout):
                return False

            remaining = max(
                0.0,
                deadline - time.monotonic(),
            )

            self._process.wait(
                timeout=remaining
            )

            return (
                self._process.poll() is not None
                and self._job.active_processes() == 0
            )

        except Exception:
            return False

    def finish_capture(self, timeout: float) -> bool:
        """Verify that both output readers have completed."""

        if (
            type(timeout) not in (int, float)
            or not 0 < timeout <= 30
            or not math.isfinite(timeout)
        ):
            raise ProcessError(
                "Invalid capture timeout."
            )

        deadline = time.monotonic() + timeout

        stdout_finished = self._stdout_reader.finish(
            timeout
        )

        remaining = max(
            0.0,
            deadline - time.monotonic(),
        )

        stderr_finished = self._stderr_reader.finish(
            remaining
        )

        return (
            stdout_finished
            and stderr_finished
            and not self.stdout.failed
            and not self.stderr.failed
        )

    def close(self) -> None:
        """Release job resources and unused streams."""

        if self._closed:
            return

        self._closed = True

        errors = False

        try:
            self._job.close()

        except Exception:
            errors = True

        for reader in (
            self._stdout_reader,
            self._stderr_reader,
        ):
            try:
                reader.close_unstarted()

            except Exception:
                errors = True

        if errors:
            raise ProcessError(
                "Process resource cleanup failed."
            )