"""Offline only. All fixture writes are confined to a temporary directory."""
import tempfile
from pathlib import Path

from scripts.pushguard_demo import fixture, run, MARK


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for middle in (b"v1", MARK):
            fixture(root, name="cli.py", middle=middle)
            ok, text = run(root, preview=True, language="Hinglish")
            clean = middle != MARK
            if (ok or "GIT_HISTORY_PROOF_INSUFFICIENT" not in text
                    or ("Commit sujhav" in text) != clean or ("README" in text) != clean
                    or ("OUTGOING_GITLEAKS" in text) == clean):
                raise RuntimeError("Offline guidance check failed")
            print("SIMULATED scanner | publication blocked")
            for row in text.splitlines():
                if not row.startswith("binding="):
                    print(row)


if __name__ == "__main__":
    main()
