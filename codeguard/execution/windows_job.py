import ctypes
import math
import os
import time

from ctypes import wintypes


class JobError(RuntimeError):
    """Raised when process containment cannot be guaranteed."""


JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000

JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9

SIZE_T = ctypes.c_size_t
ULONG_PTR = ctypes.c_size_t
LARGE_INTEGER = ctypes.c_int64
ULONGLONG = ctypes.c_uint64


class IO_COUNTERS(ctypes.Structure):

    _fields_ = [
        ("ReadOperationCount", ULONGLONG),
        ("WriteOperationCount", ULONGLONG),
        ("OtherOperationCount", ULONGLONG),
        ("ReadTransferCount", ULONGLONG),
        ("WriteTransferCount", ULONGLONG),
        ("OtherTransferCount", ULONGLONG),
    ]


class BASIC_LIMIT_INFORMATION(ctypes.Structure):

    _fields_ = [
        ("PerProcessUserTimeLimit", LARGE_INTEGER),
        ("PerJobUserTimeLimit", LARGE_INTEGER),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", SIZE_T),
        ("MaximumWorkingSetSize", SIZE_T),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ULONG_PTR),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class EXTENDED_LIMIT_INFORMATION(ctypes.Structure):

    _fields_ = [
        ("BasicLimitInformation", BASIC_LIMIT_INFORMATION),
        ("IoInfo", IO_COUNTERS),
        ("ProcessMemoryLimit", SIZE_T),
        ("JobMemoryLimit", SIZE_T),
        ("PeakProcessMemoryUsed", SIZE_T),
        ("PeakJobMemoryUsed", SIZE_T),
    ]


class BASIC_ACCOUNTING_INFORMATION(ctypes.Structure):

    _fields_ = [
        ("TotalUserTime", LARGE_INTEGER),
        ("TotalKernelTime", LARGE_INTEGER),
        ("ThisPeriodTotalUserTime", LARGE_INTEGER),
        ("ThisPeriodTotalKernelTime", LARGE_INTEGER),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
    ]


def _load_kernel32():
    """Load the required Windows APIs."""

    if os.name != "nt":
        raise JobError(
            "Windows Job Objects are unavailable."
        )

    kernel32 = ctypes.WinDLL(
        "kernel32",
        use_last_error=True,
    )

    kernel32.CreateJobObjectW.argtypes = [
        ctypes.c_void_p,
        wintypes.LPCWSTR,
    ]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE

    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL

    kernel32.AssignProcessToJobObject.argtypes = [
        wintypes.HANDLE,
        wintypes.HANDLE,
    ]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL

    kernel32.IsProcessInJob.argtypes = [
        wintypes.HANDLE,
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.BOOL),
    ]
    kernel32.IsProcessInJob.restype = wintypes.BOOL

    kernel32.TerminateJobObject.argtypes = [
        wintypes.HANDLE,
        wintypes.UINT,
    ]
    kernel32.TerminateJobObject.restype = wintypes.BOOL

    kernel32.QueryInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryInformationJobObject.restype = wintypes.BOOL

    kernel32.CloseHandle.argtypes = [
        wintypes.HANDLE,
    ]
    kernel32.CloseHandle.restype = wintypes.BOOL

    return kernel32


class WindowsJob:
    """Manage an unnamed, restricted Windows Job Object."""

    def __init__(self) -> None:

        self._kernel32 = _load_kernel32()
        self._handle = None
        self._assigned = False

        handle = self._kernel32.CreateJobObjectW(
            None,
            None,
        )

        if not handle:
            raise JobError(
                "Unable to create Windows Job Object."
            )

        self._handle = handle

        try:
            self._configure()

        except BaseException:
            self.close()
            raise

    def _require_handle(self):
        """Reject operations on a closed job."""

        if self._handle is None:
            raise JobError(
                "Windows Job Object is closed."
            )

        return self._handle

    def _configure(self) -> None:
        """Restrict execution to one active process."""

        limits = EXTENDED_LIMIT_INFORMATION()

        limits.BasicLimitInformation.LimitFlags = (
            JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            | JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        )

        limits.BasicLimitInformation.ActiveProcessLimit = 1

        success = self._kernel32.SetInformationJobObject(
            self._require_handle(),
            JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(limits),
            ctypes.sizeof(limits),
        )

        if not success:
            raise JobError(
                "Unable to configure process containment."
            )

    def assign(self, process_handle: int) -> None:
        """Assign a suspended process before it begins execution."""

        if self._assigned:
            raise JobError(
                "Job already contains an assigned process."
            )

        if (
            type(process_handle) is not int
            or process_handle <= 0
        ):
            raise JobError(
                "Invalid process handle."
            )

        handle = self._require_handle()

        success = self._kernel32.AssignProcessToJobObject(
            handle,
            process_handle,
        )

        if not success:
            raise JobError(
                "Process containment assignment failed."
            )

        self._assigned = True

        contained = wintypes.BOOL()

        verified = self._kernel32.IsProcessInJob(
            process_handle,
            handle,
            ctypes.byref(contained),
        )

        if not verified or not contained.value:
            raise JobError(
                "Process containment verification failed."
            )

    def active_processes(self) -> int:
        """Return the current number of active processes."""

        information = BASIC_ACCOUNTING_INFORMATION()

        returned = wintypes.DWORD()

        success = self._kernel32.QueryInformationJobObject(
            self._require_handle(),
            JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION,
            ctypes.byref(information),
            ctypes.sizeof(information),
            ctypes.byref(returned),
        )

        if not success:
            raise JobError(
                "Unable to verify active processes."
            )

        if returned.value != ctypes.sizeof(information):
            raise JobError(
                "Incomplete job accounting information."
            )

        return int(information.ActiveProcesses)

    def terminate_tree(self, timeout: float) -> bool:
        """Terminate contained processes and verify completion."""

        if (
            type(timeout) not in (int, float)
            or not 0 < timeout <= 30
            or not math.isfinite(timeout)
        ):
            raise JobError(
                "Invalid cleanup timeout."
            )

        deadline = time.monotonic() + timeout

        if self.active_processes() == 0:
            return True

        success = self._kernel32.TerminateJobObject(
            self._require_handle(),
            1,
        )

        if not success:
            return self.active_processes() == 0

        while True:

            if self.active_processes() == 0:
                return True

            remaining = deadline - time.monotonic()

            if remaining <= 0:
                return False

            time.sleep(min(0.01, remaining))

    def close(self) -> None:
        """Release the job handle and trigger kill-on-close."""

        if self._handle is None:
            return

        success = self._kernel32.CloseHandle(
            self._handle
        )

        if not success:
            raise JobError(
                "Unable to release Windows Job Object."
            )

        self._handle = None

    def __enter__(self):
        self._require_handle()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False