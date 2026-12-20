# Automatic test discovery and failure diagnosis

Based on develop 7da1a1f. Run from the trusted disposable fixture root with the existing CodeGuard virtual environment active and TestGuard image configured. The CLI takes one goal. No path, node ID or line input is needed.

```powershell
codeguard discover-repair "Fix addition so the function returns the sum"
codeguard discover-repair "जोड़ ठीक करो" --language Hindi --cloud
codeguard discover-repair "Addition ka bug fix karo" --language Hinglish --cloud --apply
```

Local mode stops after confirming the failure. With --cloud the existing Planner checks pricing and consent and offers a verified proposal by default. --apply enables a separate exact-byte approval, backup and post-check. If verification fails, approve rollback separately. For interrupted publication inspect the project and use codeguard patch-recover from the same root with the same audit store. Keep concurrent writers out. Avoid sharing logs containing runtime identifiers.

The goal describes expected behavior to Recovery. It never selects commands or resolves ambiguous files. This dedicated CLI leaves Smart Terminal Ask/Do, dashboard, explicit recovery-agent, independent policy and Git permissions unchanged. It does not install packages or execute host project code.

## Scope and evidence

Use one root-level ASCII Python module with a two-line Recovery-compatible arithmetic or comparison function, plus root-level test_*.py files. Each test file starts with a direct from-module import of that function. Use 2–32 distinct zero-argument test_* functions total, each with one single-line assert like assert add(3, 2) == 5. Inputs are small integer literals. Expected values are small integers or booleans. No aliases, comments, decorators, fixtures, plugins, conftest, extra modules or partial snapshots. See scripts/recovery_demo.py for the example. Resolve unsupported cases manually. Only approve trusted disposable projects.

SourceReader captures the bounded snapshot. Local AST inspection validates candidate locations without importing code. The first consent covers at most two Docker runs on identical files and checks. TestGuard compares actual collection and phases and confirms AssertionError in the reviewed file at its own line. Only one assertion with all other checks passing can proceed. Recovery confirms it again with that target first. Clean runs, collection mismatch, skips, unrelated errors, timeout and uncertain cleanup stop repair. Check observation.status and baseline.status for evidence. A confirmed mismatch is evidence of behavior, not proof of a specific root cause.

The JSON report includes discovery order, assertion lines, expected values, snapshot, runner, image, observed outcomes, confirmation order, diagnosis and any attempts. Proposal output appends the hypothesis and diff. Evidence stays within one audit session bound to root identity and a 300-second recovery deadline. Rechecks reject changed snapshots or runtimes. Saved output cannot authorize later runs. Only the existing filtered source, user goal, assertion line, failure category and optional retry expression enter the cloud packet. Keep secrets and test text out of goals. TestGuard runs with no network, host mounts or pulls, 256 MiB, half a CPU, 32 processes and 30 seconds per run. Each candidate requires approval. Passing the selected tests does not establish general correctness.

## Windows verification

From the clean feature branch, review the ZIP and copy its seven relative paths into the repository. No installation or Git staging is required.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs tests/test_discovery.py tests/test_testguard.py tests/test_recovery.py tests/test_safe_patch.py
.\.venv\Scripts\codeguard.exe discover-repair --help
.\.venv\Scripts\python.exe -m pytest -q -rs
.\.venv\Scripts\python.exe -m scripts.discovery_demo
.\.venv\Scripts\python.exe -m scripts.discovery_demo --apply
.\.venv\Scripts\python.exe -m scripts.safe_patch_demo
git diff --check
git status --short
```

Stop on any failed check. Run demos individually in an interactive PowerShell window. Review each prompt before typing YES. They use real Windows Docker Desktop and deterministic simulated OpenAI replies. The OpenAI consent text is shared with production. No live provider is used in these demos. The first checks test_sum at line 4, protects test_zero, verifies a plus instead of minus and checks original bytes. The optional second verifies applied bytes and post-checks. The last exercises Feature 20 including simulated loss of post-check evidence and approved rollback. Temporary projects are removed at exit. No actual repository repair is needed.

Linux reference verification used unittest with mocked Docker and provider. Windows CLI, full pytest and live Docker require the existing laptop environment.
