"""Windows Docker Desktop adapter. No project paths or user arguments."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from codeguard.security.sandbox import authorize

CLI = Path(r"C:\Program Files\Docker\Docker\resources\bin\docker.exe")
HOST = "npipe:////./pipe/dockerDesktopLinuxEngine"
CHECK = """import sys
try:
    compile(sys.stdin.buffer.read().decode('utf-8'), '<snippet>', 'exec')
except SyntaxError as error:
    print('INVALID', error.lineno or 0)
else:
    print('VALID')
"""


def check(source, image):
    if os.name != "nt" or not CLI.is_file():
        return "UNAVAILABLE"
    with TemporaryDirectory() as folder:
        def call(args, payload=None, timeout=5):
            return subprocess.run(
                [str(CLI), "--host", HOST, "--config", folder, *args],
                cwd=folder, env={"SystemRoot": os.environ["SystemRoot"],
                                 "TEMP": folder, "TMP": folder},
                input=payload, stdin=None if payload is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout)
        return _run(call, source, image)


def _run(call, source, image):
    if authorize(source) != image:
        return "DENIED"
    name = "codeguard-" + uuid4().hex
    args = ["run", "--name", name, "--pull=never", "--interactive",
            "--network=none", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--user=65534:65534",
            "--memory=128m", "--memory-swap=128m", "--cpus=0.5",
            "--pids-limit=16", "--log-driver=none", "--entrypoint=/usr/local/bin/python",
            image, "-I", "-B", "-S", "-c", CHECK]
    result = "UNAVAILABLE"
    cleaned = False
    try:
        proc = call(args, source.encode(), timeout=12)
        if proc.returncode == 0:
            if proc.stdout == b"VALID\n":
                result = "VALID"
            elif proc.stdout.startswith(b"INVALID ") and proc.stdout[8:].strip().isdigit():
                line = int(proc.stdout[8:])
                if 0 <= line <= len(source) + 1:
                    result = f"INVALID line {line}"
    except subprocess.TimeoutExpired:
        result = "TIMEOUT"
    except (OSError, ValueError):
        pass
    finally:
        try:
            cleaned = call(["rm", "--force", name]).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            pass
    return result if cleaned else "CLEANUP_UNKNOWN " + name
