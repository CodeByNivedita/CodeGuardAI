"""Checks for the supported, local Windows Git runtime.

Requires a trusted private binary directory and a quiescent checkout.
Directory change notifications detect changes but are not an OS sandbox.
"""

import ctypes
import os
import stat
import time
from ctypes import wintypes

from codeguard.execution.integrity import DispatchIntegrity, IntegrityError
from codeguard.execution.metadata import MAX_METADATA_ENTRIES, MAX_METADATA_DEPTH


class RuntimeChanged(IntegrityError):
    """A dispatch input changed while the guard was active."""


class RuntimeWatch:
    """Hold change notifications until the child and its readers have exited."""

    def __init__(self, guard: DispatchIntegrity):
        if os.name != "nt" or ctypes.sizeof(ctypes.c_void_p) != 8:
            raise IntegrityError("A native 64-bit Windows runtime is required.")
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        self._open = api.FindFirstChangeNotificationW
        self._open.argtypes = [wintypes.LPCWSTR, wintypes.BOOL, wintypes.DWORD]
        self._open.restype = wintypes.HANDLE
        self._wait = api.WaitForSingleObject
        self._wait.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self._wait.restype = wintypes.DWORD
        self._close = api.FindCloseChangeNotification
        self._close.argtypes = [wintypes.HANDLE]
        self._close.restype = wintypes.BOOL
        self._handles = []
        # Names, directories, attributes, size, last write and security.
        for directory in (guard.executable.parent, guard.root):
            handle = self._open(str(directory), True, 0x11F)
            if handle in (None, 0, ctypes.c_void_p(-1).value):
                raise IntegrityError("Cannot monitor runtime inputs.")
            self._handles.append(handle)
            guard._stack.callback(self._release, handle)

    def _release(self, handle):
        if not self._close(handle):
            raise RuntimeChanged("Unable to release filesystem watch.")

    def check(self):
        # Only WAIT_TIMEOUT means that a valid watch is still unsignalled.
        if any(self._wait(handle, 0) != 258 for handle in self._handles):
            raise RuntimeChanged("Runtime or repository changed.")


def verify_checkout(guard: DispatchIntegrity, deadline_ns: int) -> None:
    """Reject unsupported worktrees and pin metadata during dispatch."""
    root = guard.root
    runtime = guard.executable.parent
    if root.is_relative_to(runtime) or runtime.is_relative_to(root):
        raise IntegrityError("Git runtime must be separate from the checkout.")
    pending = [(root, 0, False)]
    remaining = MAX_METADATA_ENTRIES
    while pending:
        directory, depth, metadata = pending.pop()
        if depth > MAX_METADATA_DEPTH:
            raise IntegrityError("Unsupported checkout depth.")
        if depth:
            guard._open_protected(directory, directory=True)
        seen = set()
        with os.scandir(directory) as entries:
            for entry in entries:
                if time.monotonic_ns() >= deadline_ns:
                    raise TimeoutError("Checkout verification exceeded the deadline.")
                remaining -= 1
                if remaining < 0:
                    raise IntegrityError("Checkout inspection limit exceeded.")
                name = entry.name.casefold()
                if name in seen or name.endswith((" ", ".")) or ":" in name:
                    raise IntegrityError("Ambiguous checkout path.")
                seen.add(name)
                path = directory / entry.name
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                    raise IntegrityError("Unsupported checkout link.")
                if not metadata:
                    if name == ".gitmodules" or (name == ".git" and (depth or entry.name != name)):
                        raise IntegrityError("Nested repositories and submodules are unsupported.")
                    if not depth and name.endswith((".dll", ".local", ".manifest")):
                        raise IntegrityError("Unsupported loader input in working directory.")
                if stat.S_ISDIR(info.st_mode):
                    pending.append((path, depth + 1, metadata or name == ".git"))
                elif stat.S_ISREG(info.st_mode):
                    if metadata:
                        guard._open_protected(path, directory=False)
                else:
                    raise IntegrityError("Unsupported checkout object.")
