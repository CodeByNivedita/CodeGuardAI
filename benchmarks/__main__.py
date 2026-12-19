"""Standalone only. Process-wide test doubles must never run inside a service."""
import json
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from time import perf_counter_ns
from unittest.mock import patch

from benchmarks.report import render, summarize
from benchmarks.scenarios import CASES, evaluate


def measure(case):
    blocked = False

    def deny(*args, **kwargs):
        nonlocal blocked
        blocked = True
        raise PermissionError

    with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink), \
            patch("socket.socket", deny), patch("socket.create_connection", deny), \
            patch("socket.getaddrinfo", deny), patch("subprocess.Popen", deny), patch("os.system", deny):
        start = perf_counter_ns()
        try:
            state = "PASS" if evaluate(case) is True else "MISMATCH"
        except Exception:
            state = "ERROR"
        elapsed = perf_counter_ns() - start
    return case[1], "BLOCKED" if blocked else state, elapsed


def main(args):
    if args not in ([], ["--json"], ["--language", "English"], ["--language", "Hindi"],
                    ["--language", "Hinglish"]):
        print("Usage: python -B -m benchmarks [--json | --language English|Hindi|Hinglish]")
        return 2
    try:
        report = summarize([measure(case) for case in CASES])
        output = (json.dumps(report, sort_keys=True) if args == ["--json"]
                  else render(report, args[1] if args else "English"))
        print(output)
        return int(report["overall"]["failed"] != 0)
    except KeyboardInterrupt:
        print("CANCELLED", file=sys.stderr)
        return 130
    except Exception:
        print("Benchmark unavailable", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
