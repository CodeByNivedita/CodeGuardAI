"""One command for the offline CodeGuard walkthrough and machine-readable results."""
import json
import sys

from benchmarks.report import render
from scripts.mvp_validation import validate


def display(report):
    print("CodeGuard AI | OFFLINE SIMULATION | LIVE PUBLICATION BLOCKED")
    print("Disposable Python project | simulated planner, worker and approvals")
    labels = {
        "refusal": "Mixed request rejected and test refusal respected",
        "workflow": "Local Ask, four reviews, patch, protected checks and receipt isolation",
        "benchmarks": "20 behavioral cases",
    }
    for name, state in report["checks"].items():
        print(f"[{state}] {labels[name]}")
    if report["checks"]["workflow"] == "PASS":
        print("  calc.py   return a - b  ->  return a + b")
        print("  APPLIED in temporary fixture | production reader rejected demo proof")
    if report["benchmark"] is not None:
        print(render(report["benchmark"], "English"))
    print("Live provider, pinned scanner and integrated Docker pending | hosted CI unconfirmed")
    print(report["result"])


def main(args):
    if args not in ([], ["--json"], ["--benchmark-json"]):
        print("Usage: python -B -m scripts.mvp_demo [--json | --benchmark-json]", file=sys.stderr)
        return 2
    try:
        report = validate()
        if not args:
            display(report)
        elif args == ["--json"]:
            print(json.dumps(report, sort_keys=True))
        elif report["benchmark"] is not None:
            print(json.dumps(report["benchmark"], sort_keys=True))
        else:
            print("Benchmark unavailable", file=sys.stderr)
        return 0 if report["result"] == "OFFLINE_PASS" else 1
    except KeyboardInterrupt:
        print("Demo cancelled", file=sys.stderr)
        return 130
    except Exception:
        print("Demo unavailable", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
