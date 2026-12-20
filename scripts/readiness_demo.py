"""Offline process only. No real scanner, engine, credentials or approvals."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from scripts import validate_candidate as v
from scripts.validation_demo import demo


def main():
    print(demo())
    result = v.c.testguard.decode(b'[0,"MATCH",["PASS"],"8.4","3.13"]', 1)
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
        "CODEGUARD_TESTGUARD_IMAGE": "sha256:" + "a"*64,
        "CODEGUARD_TESTGUARD_DESCRIPTOR": "sha256:" + "b"*64,
    }), patch.object(tempfile, "tempdir", folder), (
        patch.object(v.c, "FORMAT", "SIMULATION")
    ), patch.object(v, "temp_root", return_value=Path(folder)), patch.object(
        v, "diagnose", return_value="SCANNER_OBSERVED_PASS"
    ), patch.object(v.c, "scan", return_value="a"*64), patch.object(
        v.c.testguard, "execute", return_value=result
    ), patch.object(v, "matches", return_value=True), patch.object(
        v, "consent", return_value=True
    ), patch.object(v.r, "interactive", return_value=True):
        if v.main() != "SIMULATED_ACCEPTED":
            raise RuntimeError("Offline simulation incomplete")


if __name__ == "__main__":
    main()
