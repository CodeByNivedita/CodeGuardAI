# Feature 07 · Orchestrator

Author · Nivedita Kasaudhan

Use the installed CLI from the root of a supported Windows repository. Only the two exact Git templates are registered. No shell, repository scripts, HTTP service or LLM are involved.

## Verify in the existing test shell

Run `python -m pytest tests/test_orchestrator.py tests/test_execution_integration.py tests/test_history.py tests/test_cli.py -q -rs`. The Windows end-to-end test needs the same isolated CODEGUARD_TEST_RUNTIME, CODEGUARD_TEST_GIT_SHA256 and CODEGUARD_TEST_DLL_SHA256 as the four executor cases. It fails if these inputs are absent on Windows. It uses a temporary repository and private settings, never the operator's live policy. Keep the original independent pins.

## Operator settings

The CLI ignores test variables and project configuration for trust. A trusted operator installs a UTF-8 file without BOM at `%LOCALAPPDATA%\CodeGuardAI\runtime.json` outside repositories. The first run attempt initializes private history and refuses execution if settings are absent. Create the file inside that private folder so it inherits the user-only ACL. Do not overwrite an existing policy. Only trust an explicitly reviewed canonical project root and an independently verified isolated Git installation. The example is deliberately invalid.

```json
{
  "policy": {
    "schema_version": 1,
    "policy_version": "1.0.0",
    "default_decision": "DENY",
    "allowed_operations": ["git_status", "current_branch"],
    "trusted_roots": ["C:\\Projects\\ReviewedDemo"],
    "trusted_git_executable": "C:\\TrustedRuntime\\git.exe",
    "trusted_git_sha256": "<approved executable SHA-256>",
    "trusted_git_dependencies_sha256": "<approved manifest digest>",
    "permit_ttl_seconds": 30
  },
  "dependencies": {
    "example.dll": "<replace this mapping with all approved DLL names and hashes>"
  }
}
```

Use lowercase SHA-256 hex strings. The dependency digest uses `codeguard.execution.dependencies.compute_dependency_digest` over the approved name-to-hash mapping. Never generate trust from the files under inspection. Missing trust, invalid ACLs, unexpected configuration and unsupported repository metadata block execution. The installation, operator profile and app-data location must be trusted. Keep the settings out of Git.

```powershell
codeguard policy
codeguard run -- git status
codeguard run -- git branch --show-current
codeguard history --limit 10
codeguard history --status DENIED
```

Policy inspection creates no session and makes no execution promise. History requires initialized storage. The controller records session start and end for rejected input, with no fabricated policy or execution if resolution or configuration fails. A required approval blocks dispatch because Phase 1 has no approval UI. An observed interruption closes the session as INTERRUPTED when possible. If a writer disappears, confirm termination independently before using HistoryStore.recover_interrupted for that specific session. Never auto-retry uncertain execution.

## Service contract

`Orchestrator(project_root).run_action(argv)` returns an immutable Outcome with status, session_id, reason, exit_code, process_exit_code and transient sanitized stdout/stderr. Use `policy()` for per-template decisions and `history(status=None, limit=20, offset=0)` for session/event pairs. A trusted host may override the private directory using the directory keyword. Never expose that parameter to clients. Persist only the existing allowlisted audit records. COMPLETED refers to an audited command, without any claim of verified repair.

CLI exit codes are 0 success, 1 failure or uncertainty, 2 invalid input, 3 denied, 4 explicit approval decline (reserved), 5 budget exhausted and 6 conflict. A child exit code stays separate.

## Acceptance evidence required

SEC-01 needs both real Windows round trips and unchanged project snapshots. SEC-02 through SEC-05 require registry, context, policy, trusted runtime and permit rejection tests. SEC-06 requires real process cleanup checks. SEC-07 requires output and database checks. SEC-08 requires audit failure, conflict and interruption checks. Review the full Windows suite and manual CLI evidence before signing off Phase 1. Local registration uses the .codeguard directory as a marker. init validates the canonical root and marker, prepares private history without pruning, then creates the marker if missing. It never grants trust or creates a session. If marker creation fails, the private database may already be initialized. The first run still prepares history for projects without a marker.
