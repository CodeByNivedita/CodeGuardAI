# ProofGuard for verified repairs

Run from the same trusted fixture, existing environment and private audit account.
A Smart Terminal repair, discover-repair or recovery-agent now records a local
receipt automatically after a verified proposal, verified publication or confirmed
restoration. The outcome shows the session ID and receipt SHA-256. Retain the
digest separately if you need an independent comparison.

```powershell
codeguard proof-report SESSION_ID
```

Replace SESSION_ID with the 32 lowercase hex digits printed after session=.
The command reads local evidence and the supported snapshot. It does not
execute tests, send text, apply edits, approve requests or authorize a push.

| Kind | What must match now | Historical meaning |
| --- | --- | --- |
| PROPOSAL | Original snapshot | A separate candidate passed. Workspace was not patched. |
| APPLIED | Candidate snapshot | Publication and a fresh post-check passed. |
| RESTORED | Original snapshot | Patch verification failed and approved restore finished. |

SUCCESS refers to receipt consistency. RESTORED keeps the repair status FAILED.
CONFLICT means changed or unavailable current scope. INCONCLUSIVE covers missing
or invalid receipts, absent audit, wrong project or unavailable keys. Rerun the
reviewed workflow for new evidence. Old sessions, diagnosis only, denied
operations, unverified edits and interrupted recovery do not earn a receipt.
If receipt storage fails after publication, inspect the reported patch state
before retrying. Audit completion and receipt persistence are separate writes.
Use patch-recover for a pending journal.

## Boundaries

Version codeguard.repair.v1 binds the project and directory identity, exact
base and candidate snapshots, replacement digest (path plus old/new byte
hashes), unchanged test file hashes, ordered checks, assertion line, worker,
configured image identifier, Python and pytest versions, results and audited
approval event references and usage. The policy field fingerprints normalized
installed Python source for the listed repair and sandbox modules. It does
not attest loaded memory or a Git policy decision. Use the normal source
installation and restart after updates. Keep concurrent writers out.

The private audit directory contains proof-SESSION_ID.json plus its .key.
Each record uses the existing Safe Patch HMAC-SHA256 framing with a separate
random local key. Never share either file. No source, raw tests, model replies,
authorization codes or traceback are stored in the proof. SQLite schema is
unchanged. Audit pruning or deletion invalidates reports. The separate proof
files remain until manually removed according to local retention needs.
Only remove matching proof files, never patch recovery files or backups.

Local HMAC is not a public signature. An attacker controlling the key, audit
and local machine can forge records. The check is point-in-time, with no
age-based expiry. It compares the configured image ID without contacting
Docker. It cannot prove provider identity, general correctness, whole Git
tree integrity, secret scanning or release readiness. Only the existing
bounded snapshot is covered. There is no PushGuard in this feature.

## Windows checks

Run automated tests in the repository root. No provider or Docker approval
is needed for these tests. Run each demo separately on a trusted machine.
The demos use real Docker, simulated provider replies and a disposable audit
store. Review each random code prompt. After checking a matching receipt,
the demo edits a temporary test and requires CONFLICT. Temporary files are
removed on exit. No real project file is changed by the demos.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs tests/test_proof_guard.py tests/test_history.py tests/test_discovery.py tests/test_recovery.py tests/test_safe_patch.py tests/test_terminal_repair.py tests/test_testguard.py
.\.venv\Scripts\python.exe -m codeguard.cli proof-report --help
.\.venv\Scripts\python.exe -m pytest -q -rs
.\.venv\Scripts\python.exe -m scripts.proof_guard_demo
.\.venv\Scripts\python.exe -m scripts.proof_guard_demo --apply
```
