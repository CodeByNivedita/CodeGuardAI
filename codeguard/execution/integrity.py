"""Dispatch-time integrity protection for Windows Git execution."""

import ctypes
import hashlib
import hmac
import os
import stat

from contextlib import ExitStack
from ctypes import wintypes
from pathlib import Path

from codeguard.core.context import canonicalize_root

from codeguard.security.config import (
    SafetyConfig,
    validate_policy_config,
)

from codeguard.security.repository import (
    GitRepositoryVerifier,
)


MAX_EXECUTABLE_BYTES = 256 * 1024 * 1024
HASH_CHUNK_SIZE = 65536

GENERIC_READ = 0x80000000

FILE_READ_ATTRIBUTES = 0x0080

FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002

OPEN_EXISTING = 3

FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000

FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400
FILE_ATTRIBUTE_DIRECTORY = 0x00000010

INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class IntegrityError(RuntimeError):
    """Raised when dispatch integrity cannot be established."""


class FILE_INFORMATION(ctypes.Structure):

    _fields_ = [
        ("dwFileAttributes", wintypes.DWORD),
        ("ftCreationTime", wintypes.FILETIME),
        ("ftLastAccessTime", wintypes.FILETIME),
        ("ftLastWriteTime", wintypes.FILETIME),
        ("dwVolumeSerialNumber", wintypes.DWORD),
        ("nFileSizeHigh", wintypes.DWORD),
        ("nFileSizeLow", wintypes.DWORD),
        ("nNumberOfLinks", wintypes.DWORD),
        ("nFileIndexHigh", wintypes.DWORD),
        ("nFileIndexLow", wintypes.DWORD),
    ]


def _load_kernel32():
    """Load required Windows filesystem functions."""

    if os.name != "nt":
        raise IntegrityError(
            "Windows integrity protection is unavailable."
        )

    kernel32 = ctypes.WinDLL(
        "kernel32",
        use_last_error=True,
    )

    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]

    kernel32.CreateFileW.restype = wintypes.HANDLE

    kernel32.GetFileInformationByHandle.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(FILE_INFORMATION),
    ]

    kernel32.GetFileInformationByHandle.restype = (
        wintypes.BOOL
    )

    kernel32.ReadFile.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]

    kernel32.ReadFile.restype = wintypes.BOOL

    kernel32.GetDriveTypeW.argtypes = [
        wintypes.LPCWSTR,
    ]

    kernel32.GetDriveTypeW.restype = wintypes.UINT

    kernel32.CloseHandle.argtypes = [
        wintypes.HANDLE,
    ]

    kernel32.CloseHandle.restype = wintypes.BOOL

    return kernel32


class DispatchIntegrity:
    """Hold protected filesystem handles during dispatch."""

    def __init__(
        self,
        config: SafetyConfig,
        canonical_scope: str,
    ) -> None:

        self._config = validate_policy_config(config)

        if type(canonical_scope) is not str:
            raise IntegrityError(
                "Invalid execution scope."
            )

        if canonical_scope not in self._config.trusted_roots:
            raise IntegrityError(
                "Execution scope is not trusted."
            )

        executable = self._config.trusted_git_executable
        digest = self._config.trusted_git_sha256

        if executable is None or digest is None:
            raise IntegrityError(
                "Trusted executable identity is missing."
            )

        self.root = Path(canonical_scope)
        self.executable = Path(executable)

        self._expected_digest = digest
        self._kernel32 = _load_kernel32()
        self._stack = ExitStack()
        self._locked_directories: set[Path] = set()

        self._entered = False
        self._closed = False

    def _close_handle(self, handle) -> None:
        """Release a protected filesystem handle."""

        if not self._kernel32.CloseHandle(handle):
            raise IntegrityError(
                "Unable to release integrity handle."
            )

    def _information(self, handle) -> FILE_INFORMATION:
        """Read filesystem identity from an opened handle."""

        information = FILE_INFORMATION()

        success = (
            self._kernel32.GetFileInformationByHandle(
                handle,
                ctypes.byref(information),
            )
        )

        if not success:
            raise IntegrityError(
                "Unable to inspect filesystem handle."
            )

        if (
            information.dwFileAttributes
            & FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise IntegrityError(
                "Reparse points are unsupported."
            )

        return information

    def _check_local_drive(self, path: Path) -> None:
        """Require an absolute path on a fixed local drive."""

        if not path.is_absolute():
            raise IntegrityError(
                "Absolute path required."
            )

        if path.drive.startswith("\\\\"):
            raise IntegrityError(
                "Network paths are unsupported."
            )

        drive_type = self._kernel32.GetDriveTypeW(
            path.anchor
        )

        # DRIVE_FIXED
        if drive_type != 3:
            raise IntegrityError(
                "A fixed local drive is required."
            )

    def _open_protected(
        self,
        path: Path,
        *,
        directory: bool,
    ):
        """Open a handle without permitting delete sharing."""

        access = (
            FILE_READ_ATTRIBUTES
            if directory
            else GENERIC_READ
        )

        sharing = FILE_SHARE_READ

        if directory:
            sharing |= FILE_SHARE_WRITE

        flags = FILE_FLAG_OPEN_REPARSE_POINT

        if directory:
            flags |= FILE_FLAG_BACKUP_SEMANTICS

        handle = self._kernel32.CreateFileW(
            str(path),
            access,
            sharing,
            None,
            OPEN_EXISTING,
            flags,
            None,
        )

        if handle in (None, 0, INVALID_HANDLE_VALUE):
            raise IntegrityError(
                "Unable to acquire protected filesystem handle."
            )

        self._stack.callback(
            self._close_handle,
            handle,
        )

        information = self._information(handle)

        is_directory = bool(
            information.dwFileAttributes
            & FILE_ATTRIBUTE_DIRECTORY
        )

        if is_directory != directory:
            raise IntegrityError(
                "Unexpected filesystem object type."
            )

        if not directory:
            if information.nNumberOfLinks != 1:
                raise IntegrityError(
                    "Hard-linked files are unsupported."
                )

        return handle

    def _protect_directory_chain(
        self,
        directory: Path,
    ) -> None:
        """Protect directory components against replacement."""

        self._check_local_drive(directory)

        components = reversed(
            (directory, *directory.parents)
        )

        for component in components:

            if component == Path(component.anchor):
                continue

            if component in self._locked_directories:
                continue

            self._open_protected(
                component,
                directory=True,
            )

            self._locked_directories.add(component)

        canonical = canonicalize_root(directory)

        if str(canonical) != str(directory):
            raise IntegrityError(
                "Canonical directory changed."
            )

    def _verify_executable(self) -> None:
        """Hash the executable through its protected handle."""

        if self.executable.name.lower() != "git.exe":
            raise IntegrityError(
                "Windows execution requires git.exe."
            )

        for root in self._config.trusted_roots:
            if self.executable.is_relative_to(Path(root)):
                raise IntegrityError(
                    "Project-controlled executable rejected."
                )

        self._protect_directory_chain(
            self.executable.parent
        )

        handle = self._open_protected(
            self.executable,
            directory=False,
        )

        information = self._information(handle)

        expected_size = (
            information.nFileSizeHigh << 32
        ) | information.nFileSizeLow

        if not 0 < expected_size <= MAX_EXECUTABLE_BYTES:
            raise IntegrityError(
                "Invalid executable size."
            )

        digest = hashlib.sha256()

        buffer = ctypes.create_string_buffer(
            HASH_CHUNK_SIZE
        )

        total = 0

        while True:
            received = wintypes.DWORD()

            success = self._kernel32.ReadFile(
                handle,
                buffer,
                HASH_CHUNK_SIZE,
                ctypes.byref(received),
                None,
            )

            if not success:
                raise IntegrityError(
                    "Executable integrity read failed."
                )

            if received.value == 0:
                break

            total += received.value

            if total > expected_size:
                raise IntegrityError(
                    "Executable size changed."
                )

            digest.update(
                buffer.raw[:received.value]
            )

        if total != expected_size:
            raise IntegrityError(
                "Incomplete executable integrity check."
            )

        if not hmac.compare_digest(
            digest.hexdigest(),
            self._expected_digest,
        ):
            raise IntegrityError(
                "Executable integrity mismatch."
            )

        if str(
            self.executable.resolve(strict=True)
        ) != str(self.executable):
            raise IntegrityError(
                "Executable path changed."
            )

    def _verify_repository(self) -> None:
        """Protect the root and core Git configuration."""

        self._protect_directory_chain(self.root)

        git_directory = self.root / ".git"

        self._protect_directory_chain(git_directory)

        config_path = git_directory / "config"

        self._open_protected(
            config_path,
            directory=False,
        )

        head_path = git_directory / "HEAD"

        self._open_protected(
            head_path,
            directory=False,
        )

        for name in ("objects", "refs"):
            self._protect_directory_chain(
                git_directory / name
            )

        index_path = git_directory / "index"

        try:
            metadata = index_path.lstat()

        except FileNotFoundError:
            pass

        else:
            if not stat.S_ISREG(metadata.st_mode):
                raise IntegrityError(
                    "Invalid Git index."
                )

            self._open_protected(
                index_path,
                directory=False,
            )

        verifier = GitRepositoryVerifier()

        if verifier.verify(
            self.root,
            self.executable,
        ) is not True:
            raise IntegrityError(
                "Repository integrity verification failed."
            )

    def __enter__(self):
        """Acquire dispatch protections before authorization."""

        if self._entered or self._closed:
            raise IntegrityError(
                "Integrity guard cannot be reused."
            )

        self._entered = True

        try:
            self._verify_executable()
            self._verify_repository()

            return self

        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        """Release all acquired filesystem handles."""

        if self._closed:
            return

        self._closed = True
        self._stack.close()
        self._locked_directories.clear()

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False