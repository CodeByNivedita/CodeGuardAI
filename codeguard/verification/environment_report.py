"""Local inventory only. No importing optional packages or probing services."""
import json
import os
import sys
from importlib import metadata

CORE = ("typer", "rich", "pydantic")
BUILD = ("setuptools", "wheel")
EXTRAS = ("pytest", "langgraph", "langchain-core", "fastapi", "uvicorn")


def installed(name):
    try:
        metadata.version(name)
    except metadata.PackageNotFoundError:
        return "MISSING"
    except Exception:
        return "UNKNOWN"
    return "PRESENT"


def inventory():
    packages = {name: installed(name) for name in CORE + BUILD + EXTRAS}
    return dict(python="SUPPORTED_RANGE" if sys.version_info >= (3, 10) else "OUT_OF_RANGE",
                platform="WINDOWS" if os.name == "nt" else "OTHER",
                packages=packages, compatibility="UNVERIFIED", pinned_gitleaks="PENDING",
                integrated_docker="PENDING", publication="BLOCKED")


def main(args):
    if args not in ([], ["--json"]):
        return 2
    data = inventory()
    if args:
        print(json.dumps(data, sort_keys=True))
    else:
        print("PYTHON", data["python"], data["platform"])
        for name, state in data["packages"].items():
            print(name, state)
        print("INVENTORY ONLY | COMPATIBILITY UNVERIFIED")
        print("GITLEAKS + DOCKER PENDING | LIVE PUBLICATION BLOCKED")
    return 0 if data["python"] == "SUPPORTED_RANGE" and all(
        data["packages"][name] == "PRESENT" for name in CORE) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
