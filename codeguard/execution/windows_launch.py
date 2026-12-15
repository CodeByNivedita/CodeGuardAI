import ctypes
import os
import subprocess
import time

from ctypes import wintypes
from typing import Callable

from codeguard.execution.process import GitProcess
from codeguard.execution.windows_job import WindowsJob


CREATE_SUSPENDED = 0x00000004

TH32CS_SNAPTHREAD = 0x00000004

THREAD_SUSPEND_RESUME = 0x0002
THREAD_QUERY_LIMITED_INFORMATION = 0x0800

PROCESS_TERMINATE = 0x0001
PROCESS_SET_QUOTA = 0x0100
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

ERROR_NO_MORE_FILES = 18

INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class LaunchError(RuntimeError):
    """Raised when controlled process startup fails."""

class LaunchTimeoutError(LaunchError):
    """Raised when the startup deadline expires."""


class THREADENTRY32(ctypes.Structure):

    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ThreadID", wintypes.DWORD),
        ("th32OwnerProcessID", wintypes.DWORD),
        ("tpBasePri", wintypes.LONG),
        ("tpDeltaPri", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
    ]


def _load_kernel32():

    if os.name != "nt":
        raise LaunchError(
            "Windows process control is unavailable."
        )

    kernel32 = ctypes.WinDLL(
        "kernel32",
        use_last_error=True,
    )

    kernel32.CreateToolhelp32Snapshot.argtypes = [
        wintypes.DWORD,
        wintypes.DWORD,
    ]

    kernel32.CreateToolhelp32Snapshot.restype = (
        wintypes.HANDLE
    )

    for name in ("Thread32First", "Thread32Next"):
        function = getattr(kernel32, name)

        function.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(THREADENTRY32),
        ]

        function.restype = wintypes.BOOL

    kernel32.OpenThread.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]

    kernel32.OpenThread.restype = wintypes.HANDLE

    kernel32.OpenProcess.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]

    kernel32.OpenProcess.restype = wintypes.HANDLE

    kernel32.GetProcessIdOfThread.argtypes = [
        wintypes.HANDLE,
    ]

    kernel32.GetProcessIdOfThread.restype = wintypes.DWORD

    kernel32.ResumeThread.argtypes = [
        wintypes.HANDLE,
    ]

    kernel32.ResumeThread.restype = wintypes.DWORD

    kernel32.CloseHandle.argtypes = [
        wintypes.HANDLE,
    ]

    kernel32.CloseHandle.restype = wintypes.BOOL

    return kernel32


def _close_handle(kernel32, handle) -> None:

    if handle not in (None, 0, INVALID_HANDLE_VALUE):

        if not kernel32.CloseHandle(handle):
            raise LaunchError(
                "Windows handle cleanup failed."
            )


def _find_initial_thread(
    kernel32,
    process_id: int,
) -> int:
    """Require exactly one thread in the suspended process."""

    snapshot = kernel32.CreateToolhelp32Snapshot(
        TH32CS_SNAPTHREAD,
        0,
    )

    if snapshot in (None, 0, INVALID_HANDLE_VALUE):
        raise LaunchError(
            "Unable to inspect process threads."
        )

    try:
        entry = THREADENTRY32()
        entry.dwSize = ctypes.sizeof(THREADENTRY32)

        found = []

        success = kernel32.Thread32First(
            snapshot,
            ctypes.byref(entry),
        )

        if not success:
            raise LaunchError(
                "Unable to enumerate process threads."
            )

        while success:

            if entry.dwSize < 16:
                raise LaunchError(
                    "Incomplete thread information."
                )

            if entry.th32OwnerProcessID == process_id:
                found.append(entry.th32ThreadID)

                if len(found) > 1:
                    raise LaunchError(
                        "Unexpected process thread count."
                    )

            entry.dwSize = ctypes.sizeof(THREADENTRY32)

            success = kernel32.Thread32Next(
                snapshot,
                ctypes.byref(entry),
            )

        if ctypes.get_last_error() != ERROR_NO_MORE_FILES:
            raise LaunchError(
                "Thread enumeration failed."
            )

        if len(found) != 1:
            raise LaunchError(
                "Initial process thread not found."
            )

        return found[0]

    finally:
        _close_handle(kernel32, snapshot)


def _assign_process(
    kernel32,
    process: subprocess.Popen[bytes],
    job: WindowsJob,
) -> None:
    """Assign the suspended process to its Windows job."""

    handle = kernel32.OpenProcess(
        PROCESS_TERMINATE
        | PROCESS_SET_QUOTA
        | PROCESS_QUERY_LIMITED_INFORMATION,
        False,
        process.pid,
    )

    if not handle:
        raise LaunchError(
            "Unable to open process handle."
        )

    try:
        if process.poll() is not None:
            raise LaunchError(
                "Process exited before containment."
            )

        job.assign(handle)

        if job.active_processes() != 1:
            raise LaunchError(
                "Process containment could not be verified."
            )

    finally:
        _close_handle(kernel32, handle)


def _resume_initial_thread(
    kernel32,
    process: subprocess.Popen[bytes],
    deadline_ns: int,
    verify_inputs: Callable[[], None],
) -> None:
    """Resume the verified initial process thread."""

    thread_id = _find_initial_thread(
        kernel32,
        process.pid,
    )

    handle = kernel32.OpenThread(
        THREAD_SUSPEND_RESUME
        | THREAD_QUERY_LIMITED_INFORMATION,
        False,
        thread_id,
    )

    if not handle:
        raise LaunchError(
            "Unable to open initial process thread."
        )

    try:
        owner = kernel32.GetProcessIdOfThread(
            handle
        )

        if owner != process.pid:
            raise LaunchError(
                "Process thread ownership mismatch."
            )

        if process.poll() is not None:
            raise LaunchError(
                "Process exited before startup."
            )

        verify_inputs()
        if time.monotonic_ns() >= deadline_ns:
            raise LaunchTimeoutError("Deadline expired before thread resumption.")

        previous_count = kernel32.ResumeThread(
            handle
        )

        if previous_count != 1:
            raise LaunchError(
                "Unexpected thread suspension state."
            )

    finally:
        _close_handle(kernel32, handle)


def _start_contained_process(
    process: subprocess.Popen[bytes],
    job: WindowsJob,
    *,
    deadline_ns: int,
    verify_inputs: Callable[[], None],
) -> GitProcess:
    """Start a suspended process under verified containment."""

    managed = None

    try:
        kernel32 = _load_kernel32()

        _assign_process(
            kernel32,
            process,
            job,
        )

        managed = GitProcess(
            process,
            job,
        )

        managed.start_readers()

        if process.poll() is not None:
            raise LaunchError(
                "Process exited before startup."
            )

        if job.active_processes() != 1:
            raise LaunchError(
                "Process containment changed."
            )

        if type(deadline_ns) is not int:
            raise LaunchError(
                "Invalid execution deadline."
            )

        if time.monotonic_ns() >= deadline_ns:
            raise LaunchTimeoutError(
                "Execution deadline expired before resumption."
            )

        _resume_initial_thread(
            kernel32,
            process,
            deadline_ns,
            verify_inputs,
        )

        return managed

    except BaseException as original_error:

        cleanup_failed = False

        # Terminate all contained processes.
        try:
            if not job.terminate_tree(3.0):
                cleanup_failed = True

        except Exception:
            cleanup_failed = True

        # Handle failures occurring before job assignment.
        try:
            if process.poll() is None:
                process.kill()

            process.wait(timeout=3.0)

            if process.poll() is None:
                cleanup_failed = True

        except Exception:
            cleanup_failed = True

        # Independently verify job cleanup.
        try:
            if job.active_processes() != 0:
                cleanup_failed = True

        except Exception:
            cleanup_failed = True

        # Release readers and stream resources.
        if managed is not None:

            try:
                if not managed.finish_capture(3.0):
                    cleanup_failed = True

            except Exception:
                cleanup_failed = True

            try:
                managed.close()

            except Exception:
                cleanup_failed = True

        else:
            for stream in (
                process.stdout,
                process.stderr,
            ):
                if stream is not None:
                    try:
                        stream.close()

                    except Exception:
                        cleanup_failed = True

            try:
                job.close()

            except Exception:
                cleanup_failed = True

        if cleanup_failed:
            raise LaunchError(
                "Process startup cleanup could not be verified."
            ) from original_error

        raise