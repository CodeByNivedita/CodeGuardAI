# Coordinated Multi-File Repair

Feature 25 builds on develop 31b7b7d. Use the existing CodeGuard environment,
private audit directory and approved TestGuard image. No new dependencies,
Git operations, dashboard changes or database migrations are required by the repair.

## Windows verification

Apply the reviewed changes-only archive at the repository root on the feature
branch. Each ZIP entry has its normalized preimage SHA-256 or NEW in its comment.
Check the archive digest and clean base before copying. Never extract the handover
reference over your checkout. From PowerShell at the CodeGuard root run

    .\.venv\Scripts\python.exe -m pytest -q -rs
    git diff --check
    .\.venv\Scripts\python.exe -m scripts.pair_demo

The interactive demo creates a temporary package, tests and private audit folder.
It prints all inputs and uses the real Smart Terminal repair route, a simulated
OpenAI reply and real TestGuard. No API key needed. Review each fresh code prompt.
Enter cancels the step. One consent covers the two baseline runs, another covers
the simulated provider, another covers three candidate runs and the last covers
two file replacements and a fresh combined post-check. No need to type commands
inside the demo. Expect PAIR VERIFIED. The temporary project and evidence are
deleted on exit. Never use the demo as a recovery tool for your own workspace.

## Smart Terminal

From a separate reviewed disposable fixture use codeguard shell for diagnosis.
Use codeguard shell --cloud only if you intend to review a possible paid call.
These are alternative requests. Each starts a new session.

    ask fix two-file discount
    do diagnose two-file discount
    do two-file discount ka bug fix karo
    do दो फ़ाइलों की छूट की गलती ठीक करो
    do apply the verified fix for two-file discount
    do two-file discount ka verified fix apply karo
    do दो फ़ाइलों की छूट का सत्यापित सुधार लागू करो

Ask stays local. Diagnosis sends nothing to a provider. The first supported
business rule rounds an integer percentage down and caps the caller's discount.
The caller function name must contain the token discount. Two production
modules, empty package initializers, one absolute helper import, a local helper
result feeding the caller return and static tests under tests/ are required.
See scripts/pair_demo.py for exact examples. Feature 24 layout and expression
restrictions apply. Each module needs one stable failing equality and at least
one passing control. At most 32 checks and 33 snapshot files. README.md and
LICENSE are outside the Python snapshot. Ordinary repair requests retain their
single-file scope.

Only the two reviewed sources, fixed rule and failing inputs/expected values go
to the model after consent. Review identifiers and numbers for sensitive data.
The shared planner limits one proposal to two expression strings keyed by
helper and caller. The controller preserves the headers, imports, line endings
and tests. Each individual edit must leave precisely the other failure. Both
edits together must pass every check in a fresh container. A passing test set
does not prove correctness beyond that set. The automated tests simulate Docker
and the provider. The interactive demo is the real execution check.

## Recovery and evidence

Stop editors, other writers and sync clients. Use trusted local NTFS. Two
sequential swaps permit temporary partial visibility. Both verified backups
are retained privately before any production write. A shared authenticated
journal tracks staged identities, parents and the four possible snapshots.
Post-check loss or a partial write requires separate rollback consent. Declining
leaves the journal pending. Preserve backups and use codeguard patch-recover
from the same fixture and account after stopping the old process. Recovery
checks both targets and tests, then offers restoration only for outstanding
changes in reverse order. A changed file, unknown staging file or missing
backup can require manual inspection. A hard crash before staging metadata is
recorded may leave an unidentified temporary file. Never blindly delete it.
POSIX locks are advisory. This does not guarantee power-loss durability.

Use codeguard proof-report SESSION_ID to check a proposal, application or
in-session restoration. The policy fingerprint changed, so prior proofs can
be stale. Evidence includes ordered targets, per-file state, test and trial
digests, approvals, usage, runtime and snapshot bindings. Partial publication
has no success proof. Resuming records recovery in the journal receipt and
audit without manufacturing a new test proof. Review conflicts manually.
