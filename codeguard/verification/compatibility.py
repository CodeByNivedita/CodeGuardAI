"""Operator-only Windows diagnostic. No trust enrollment or report export."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from codeguard.modules.pushguard import Gitleaks, probe, require

ROOT = Path(__file__).resolve().parents[2]
KEYS = ("GITLEAKS", "GITLEAKS_SHA256", "GITLEAKS_RULES", "GITLEAKS_RULES_SHA256",
        "GITLEAKS_VERSION")


def version_matches(text, expected):
    return bool(re.fullmatch(r"8\.[0-9]{1,3}\.[0-9]{1,3}", expected)
                and text in (expected, expected + "\n", expected + "\r\n"))


def temp_root():
    path = Path(os.environ["TEMP"])
    require(path.is_absolute() and len(path.drive) == 2 and ".." not in path.parts)
    path = path.resolve(strict=True)
    require(len(path.drive) == 2 and not path.is_relative_to(ROOT))
    return path


def _version(scanner, expected, deadline):
    from codeguard.execution.windows_job import WindowsJob
    from codeguard.execution.windows_launch import CREATE_SUSPENDED, _start_contained_process

    def verify():
        require(scanner.check() == scanner.identity and time.monotonic() < until)

    until = min(deadline, time.monotonic() + 5)
    with tempfile.TemporaryDirectory(dir=temp_root()) as cwd, WindowsJob() as job:
        verify()
        proc = subprocess.Popen([str(scanner.exe), "version"], cwd=cwd, shell=False,
                                env={"SystemRoot": os.environ["SystemRoot"]},
                                creationflags=CREATE_SUSPENDED | subprocess.CREATE_NO_WINDOW,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        managed = None
        try:
            managed = _start_contained_process(proc, job, deadline_ns=int(until * 1e9),
                                               verify_inputs=verify)
            proc.stdin.close()
            require(managed.wait(until - time.monotonic()) == 0)
            require(managed.terminate_tree(2) and managed.finish_capture(2))
            verify()
            out, err = managed.stdout, managed.stderr
            require(not any(s.failed or s.truncated for s in (out, err)) and not err.captured_bytes)
            text = out.sanitized_text()
            require(len(text.encode()) == out.captured_bytes and version_matches(text, expected))
        finally:
            try:
                if managed:
                    try:
                        managed.terminate_tree(2)
                    finally:
                        managed.close()
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=2)
                proc.stdin.close()


def diagnose():
    if os.name != "nt" or not all(os.environ.get("CODEGUARD_" + k) for k in KEYS):
        return "SCANNER_PENDING"
    stage = "IDENTITY_RULES"
    try:
        deadline = time.monotonic() + 20
        scanner = Gitleaks(ROOT)
        stage = "VERSION"
        _version(scanner, os.environ["CODEGUARD_GITLEAKS_VERSION"], deadline)
        stage = "PROBE"
        probe(scanner, deadline)
        require(scanner.check() == scanner.identity and time.monotonic() < deadline)
        return "SCANNER_OBSERVED_PASS"
    except (KeyboardInterrupt, EOFError):
        return "CANCELLED"
    except (TimeoutError, subprocess.TimeoutExpired):
        return "SCANNER_TIMEOUT"
    except Exception:
        return "SCANNER_" + stage + "_INCONCLUSIVE"


if __name__ == "__main__":
    status = diagnose()
    print(status, "| PUBLICATION BLOCKED")
    raise SystemExit(0 if status == "SCANNER_OBSERVED_PASS" else 2)
