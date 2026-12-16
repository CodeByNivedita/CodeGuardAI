# Feature 12 · SandboxGuard

Windows 11, Docker Desktop with Linux containers, baseline da7505e. Use an
activated development environment with the existing dashboard dependencies.
Extract this patch at the clean feature/sandbox-guard repository root.

## Verify and launch in PowerShell

Use a trusted official Python image. The example selects a moving tag once
and pins its local image ID for this terminal. Review its provenance first.
An ID prevents a later tag change from changing the selected image. It does
not authenticate the publisher. Never use an image supplied by a project.

~~~powershell
docker pull docker.io/library/python:3.13-slim
if ($LASTEXITCODE) { throw 'Image pull failed' }
$env:CODEGUARD_SANDBOX_IMAGE = docker image inspect --format '{{.Id}}' docker.io/library/python:3.13-slim
if ($LASTEXITCODE -or $env:CODEGUARD_SANDBOX_IMAGE -notmatch '^sha256:[0-9a-f]{64}$') { throw 'Check image ID' }
npm --prefix dashboard ci
if ($LASTEXITCODE) { throw 'Dependency installation failed' }
npm --prefix dashboard run build
if ($LASTEXITCODE) { throw 'Dashboard build failed' }
$env:CODEGUARD_DOCKER_TEST = '1'
try {
    python -m pytest -q -rs
    if ($LASTEXITCODE) { throw 'Check test failures' }
} finally {
    Remove-Item Env:CODEGUARD_DOCKER_TEST
}
python -m dashboard.server
~~~

The opt-in test starts two local compiler containers. Inspect skipped tests.
Keep the server link private. In Console choose Sandbox. Paste
`raise RuntimeError()` and approve. Expect valid syntax because the statement
is never executed. Try `if :` for a line 1 error. Cancel another check and
inspect Session history for the cancelled attempt. Restart the server without
CODEGUARD_SANDBOX_IMAGE to disable the feature.

## Boundary and limitations

Only the pasted text is checked, preserving indentation. No files, project
mounts, dependencies, patching, user commands or cloud model. The original
Git PolicyEngine and permits still govern Git. This separate compiler-only
policy checks the configured ID and text limits again after approval.
Do not extend this path to execute code. The local administrator, Docker
Desktop, the standard Program Files CLI, Linux engine pipe and Python image
must be trusted. The dashboard never pulls images. Docker is not a VM-level
security guarantee. Avoid secrets. SQLite records outcome markers without
snippet contents. Older builds may reject the new event names on read.

The adapter requests read-only root, no external networking, UID/GID 65534,
no capabilities, no new privileges, 128 MiB, 0.5 CPU and 16 processes.
A 12-second Docker client deadline is followed by a force-remove attempt
with a separate 5-second deadline. Client timeouts and host crashes cannot
guarantee daemon cleanup. If uncertain, inspect Docker Desktop for the
reported codeguard- container and verify its identity before removing it.
No background cleanup service is installed. Live test verifies compiler
responses and cleanup, not kernel-level enforcement of every requested limit.
