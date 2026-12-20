# Repository Doctor · Feature 14

Open Repository Doctor in the local dashboard. Check the project label and select Scan repository. Rescan after changes. A report describes a point-in-time inspection of visible evidence. The scan does not prove that dependencies are installed, tests pass, a Docker build works or a revision is ready to ship. No score is calculated.

## Integration

Use the existing trusted CodeGuard checkout and virtual environment. From the clean feature/repository-doctor branch at c5390bb run in PowerShell after saving the ZIP to Downloads.

~~~powershell
Expand-Archive -LiteralPath "$HOME\Downloads\CodeGuardAI-Feature14.zip" -DestinationPath . -Force
git status --short --untracked-files=all
python -m pytest -q -rs tests/test_repository_doctor.py tests/test_dashboard_doctor.py
python -m pytest -q -rs
npm --prefix dashboard run build
python -m dashboard.server
~~~

Use existing dashboard dependencies. If missing, restore the trusted dashboard toolchain separately with npm --prefix dashboard ci. Keep approved test settings in the current shell. Never share keys, trust pins or the dashboard link. Stop on errors.

## Interface and coverage

Authenticated POST /api/inventory requires the existing local origin, host and bearer token. No query parameters or request body. Busy returns 409. Invalid scope is denied. The worker uses the server's pinned root identity and shares the turn lock. Refreshing /api/state does not scan. The response is a version 1 Inventory from codeguard.schemas.inventory. The internal inspect_repository(root, expected) accepts the controller path and startup device/inode identity. The report is ephemeral, with component-relative evidence, declaration counts, limitations and omissions. No provider, SQLite persistence, command execution or remote lookup. An interrupted client can leave the bounded worker finishing under the lock.

Depth 4, 2,000 directory entries including excluded names, 64 attempted manifests, 256 KiB each, 2 MiB total, 2,000 candidate declarations. Directories exceeding the entry budget are omitted instead of sampling an arbitrary prefix. Hidden paths, common generated folders, virtual environments and dependency directories are excluded. Source suffixes are grouped under the nearest manifest or marker directory, falling back to the project root. Only package.json dependency groups, requirements.txt simple declarations and pyproject.toml PEP 621 declarations are parsed. Python 3.10 reports unavailable TOML support. Unsupported constraints, environment markers, includes and direct references may reduce coverage. No transitive resolution. Lockfiles, Dockerfile and tsconfig.json are filename evidence only. Directory labels and package names use conservative filters. Avoid secrets in names.

Complete means supported scope covered. Partial means omitted evidence. Empty means no visible files. Unsupported means no supported signal. NO_LOCAL_LOCK is scoped to the component and can be normal in workspaces. MULTIPLE_LOCKS calls for review.

Local regular files only. POSIX uses descriptor-relative opens and no-follow flags. Windows targets local NTFS with stable file IDs, pinned ancestor handles and reparse checks. Unsupported identities, changed files or inaccessible entries may cause omissions or denial. No guarantee of an atomic snapshot under concurrent edits. Network drives, adversarial mounts and filesystems without stable IDs are outside scope. Keep the checkout stable during scans.

## Smoke check

On the baseline expect root Python evidence and a separate dashboard component with React, FastAPI and TypeScript evidence. Check declarations, then rescan. Confirm previous modes still open. Tests use disposable fixtures for malformed input, link rejection, changed identity and rescan. Keep Windows and live results separate from Linux results.
