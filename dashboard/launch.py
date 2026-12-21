
"""Interactive local launcher. Reuse the trusted host's model and pricing."""
import getpass
import os
import re
import runpy
import sys
import warnings


def main():
    required = ("CODEGUARD_LLM_MODEL", "CODEGUARD_LLM_INPUT_RATE", "CODEGUARD_LLM_OUTPUT_RATE")
    if not all(os.environ.get(name) for name in required):
        raise SystemExit("Set the model and both verified token rates first. See docs/DASHBOARD.md.")
    if not sys.stdin.isatty():
        raise SystemExit("Use an interactive terminal.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        key = getpass.getpass("OpenAI API key (hidden): ").strip()
        github = getpass.getpass("Optional GitHub read-only token (hidden; Enter to skip): ").strip()
        if github and not re.fullmatch(r'(?:github_pat_|ghp_)[A-Za-z0-9_]{10,250}',github):
            raise SystemExit("Invalid GitHub token format. Server not started.")
    if not key:
        raise SystemExit("Empty key. Server not started.")
    os.environ["CODEGUARD_LLM_API_KEY"] = key
    if github: os.environ["CODEGUARD_GITHUB_TOKEN"] = github
    try:
        runpy.run_module("dashboard.server", run_name="__main__")
    finally:
        os.environ.pop("CODEGUARD_LLM_API_KEY", None)
        os.environ.pop("CODEGUARD_GITHUB_TOKEN", None)


if __name__ == "__main__":
    main()
