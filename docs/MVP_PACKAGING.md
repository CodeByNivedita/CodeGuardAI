# Windows MVP checks

Use a reviewed checkout and a trusted Python interpreter. These checks neither
authorize a release nor certify the scanner, Docker, model or Git runtime.

## Local inventory and build

From the project root with the existing virtual environment active, run

```powershell
python -B -m codeguard.verification.environment_report
python -B -m codeguard.verification.environment_report --json
python -I scripts/mvp_package.py --check
```

Inventory reads distribution metadata only. Exit 0 means the Python range and
core package presence checks passed. Exit 1 indicates missing or unreadable
core metadata or an unsupported Python range. Unknown arguments return 2.
Optional packages can be missing. No secret, binary identity or compatibility
is established. Existing verification.readiness checks remain separate.

The build needs pip, a compatible setuptools backend (project minimum 68)
and wheel tooling already installed. No dependency downloads or installs occur
in check mode. The script copies the reviewed Python package, README and
pyproject into temporary storage, builds one wheel, compares every Python
file byte for byte and checks archive layout and console entry point.
Use a clean checkout. Any extra Python file under codeguard can enter the
package. Build configuration is executable and must be trusted. The tool
is specific to this pure Python project and its current metadata layout.

To retain a local wheel in a new directory outside the checkout, run

```powershell
python -I scripts/mvp_package.py --build "$env:TEMP\CodeGuardWheel-$([guid]::NewGuid())"
```

## Clean installation

Only when a trusted local directory containing the core dependency wheels
and all transitive wheels is available, run the following with its absolute
path in the operator-supplied environment variable.

```powershell
python -I scripts/mvp_package.py --smoke "$env:CODEGUARD_WHEELHOUSE"
```

Use local storage, never a network share. This explicit mode creates a
temporary venv, installs the just-checked wheel there with index access off,
runs pip check and verifies the import location, version, diagnostics, CLI
help and blocked publication response from outside the checkout. It does not
exercise a real push. The temporary environment is removed on normal exit.
The current venv is unchanged. Missing dependencies or failed checks return
nonzero. Review private diagnostics locally. No automatic trust enrollment.

## CI scope

The Windows job runs on pull requests into develop and manual dispatch.
Only the disposable hosted runner fetches public Python tooling and binary
dependency wheels. Resolution can vary over time. This is not a locked build.
The job has read-only repository access, no persisted checkout credentials,
no publication step and no configured provider secrets. It exercises a clean
core CLI installation, focused tests and the offline benchmark. It does not
run the full trusted Windows regression, dashboard build or live integrations.
Benchmarks and scripts remain checkout-only. Continue to run the full suite
with the existing approved runtime before merging. Keep live publication blocked.
