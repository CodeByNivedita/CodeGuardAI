import os
class EnvironmentSecurityError(ValueError):
    """Raised when a safe environment cannot be constructed."""


def _windows_directory() -> str:
    """Obtain the Windows directory through the operating system."""

    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL(
        "kernel32",
        use_last_error=True,
    )

    get_windows_directory = kernel32.GetWindowsDirectoryW

    get_windows_directory.argtypes = [
        wintypes.LPWSTR,
        wintypes.UINT,
    ]

    get_windows_directory.restype = wintypes.UINT

    buffer = ctypes.create_unicode_buffer(32768)

    length = get_windows_directory(
        buffer,
        len(buffer),
    )

    if length == 0 or length >= len(buffer):
        raise EnvironmentSecurityError(
            "Cannot determine Windows directory."
        )

    directory = buffer.value

    if not os.path.isabs(directory):
        raise EnvironmentSecurityError(
            "Invalid Windows directory."
        )

    return directory


def build_git_environment() -> dict[str, str]:
    """Build a fresh allowlisted Git subprocess environment."""

    environment = {
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_ATTR_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_NO_LAZY_FETCH": "1",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_ALLOW_PROTOCOL": "",
        "GIT_PROTOCOL_FROM_USER": "0",
        "GIT_PAGER": "",
        "PAGER": "",
        "TERM": "dumb",
        "NO_COLOR": "1",
        "LC_ALL": "C",
        "LANG": "C",
    }

    if os.name == "nt":
        try:
            windows_directory = _windows_directory()

        except (OSError, AttributeError) as exc:
            raise EnvironmentSecurityError(
                "Windows environment verification failed."
            ) from exc

        environment["SystemRoot"] = windows_directory
        environment["WINDIR"] = windows_directory

    return environment