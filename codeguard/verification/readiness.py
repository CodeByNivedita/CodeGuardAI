"""Syntax checks only. No file lookup, subprocess, or trust enrollment."""
import os
from pathlib import PureWindowsPath
import re

from .compatibility import KEYS, ROOT, version_matches


def _valid(key, value):
    if key.endswith("_SHA256"):
        return re.fullmatch("[0-9a-f]{64}", value)
    if key.startswith("TESTGUARD_"):
        return re.fullmatch("sha256:[0-9a-f]{64}", value)
    if key.endswith("_VERSION"):
        return version_matches(value, value)
    path = PureWindowsPath(value)
    return (path.is_absolute() and re.fullmatch("[A-Za-z]:", path.drive)
            and ".." not in path.parts and not path.is_relative_to(PureWindowsPath(ROOT))
            and not re.search(r'[<>:"|?*\x00-\x1f]', value[2:])
            and not any(p.endswith((" ", ".")) or getattr(os.path, "isreserved", lambda _: False)(p)
                        for p in path.parts[1:])
            and (key in ("TEMP", "SystemRoot") or
                 (path.name and not value.endswith(("/", "\\")) and
                  (key != "GITLEAKS" or path.name.lower() == "gitleaks.exe"))))


def main():
    supported = os.name == "nt"
    print("PLATFORM", "WINDOWS" if supported else "UNSUPPORTED")
    complete = supported
    for key in (*KEYS, "TESTGUARD_IMAGE", "TESTGUARD_DESCRIPTOR", "TEMP", "SystemRoot"):
        name = key if key in ("TEMP", "SystemRoot") else "CODEGUARD_" + key
        value = os.environ.get(name)
        if not value:
            status = "MISSING"
        elif len(value) > 32767 or not _valid(key, value):
            status = "INVALID"
        else:
            status = "CONFIGURED_UNVERIFIED"
        print(name, status)
        complete &= status == "CONFIGURED_UNVERIFIED"
    print("TOOLS NOT CHECKED | LIVE PUBLICATION BLOCKED")
    return 0 if complete else 2


if __name__ == "__main__":
    raise SystemExit(main())
