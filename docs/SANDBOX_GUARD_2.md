# SandboxGuard 2.0

Run `codeguard sandbox-snapshot` from the project root in an interactive terminal. The preview shows the approved image, snapshot digest, file scope and omission count. Declining leaves the Docker backend untouched. If the selected source or image changes during review, the operation stops and requires fresh consent.

The snapshot contains eligible Python working-tree files, including eligible untracked files. The existing pinned SourceReader checks paths and file handles, excludes configured private paths and bounds files, bytes and traversal. Review the file list before approving. The scope is a bounded working-tree capture, not an atomic repository revision or a complete project health check. Source stays in local memory until it is sent by standard input to the approved local Docker worker. There are no host mounts or snapshot files to clean up. The worker compiles source without importing or running it. It identifies the first rejected file without returning source text.

The Docker worker uses the existing Windows Docker Desktop adapter with network disabled, a read-only filesystem, a non-root UID, dropped capabilities, 128 MiB RAM, no additional swap, 0.5 CPUs, 16 process slots and a 12-second client timeout. The adapter requests forced removal on completion, timeout or interruption. Unconfirmed removal yields an inconclusive result and a container identifier for inspection. The audit stores event types and outcome, without snapshot contents or filenames. The existing dashboard snippet workflow is still available.

This feature covers snapshot syntax validation. Dependency preparation, test execution and applying or rolling back repairs are outside this check.

## Windows verification

From the feature branch with the existing virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs tests/test_sandbox_snapshot.py tests/test_sandbox_guard.py
```

With Docker Desktop running and the previously approved `CODEGUARD_SANDBOX_IMAGE` restored in the current PowerShell session, run the live disposable-project test:

```powershell
$env:CODEGUARD_DOCKER_TEST = '1'
.\.venv\Scripts\python.exe -m pytest -q -rs tests/test_sandbox_snapshot.py::test_live_docker_snapshot
```

The live test verifies valid and invalid Python source in a disposable workspace without running it. Mocked adapter tests cover the configured resource limits and cleanup paths.
