# Safe Patch Application and Rollback

Feature 20 for 26406ab. Windows 11 local NTFS, trusted disposable projects only.
Use the existing trusted CLI, private audit directory and pinned TestGuard Docker environment.
Recovery still defaults to a proposal. Only the explicit recovery-agent --apply flow
can offer an edit. Ask/Do routing and the independent shell policy are unchanged.
The model supplies a bounded expression and explanation only. No shell, dependency
changes, commits, pushes or import of external diffs.

## Install from the checkout

Extract the supplied ZIP outside the checkout. From a clean feature/safe-patch-rollback
at 26406ab run the following with the actual extracted patch path. Stop on errors.

```powershell
git apply --check "$bundle\Feature20.patch"
if ($LASTEXITCODE) { throw "Wrong base or local changes" }
git apply "$bundle\Feature20.patch"
if ($LASTEXITCODE) { throw "Patch failed" }
git status --short
python -m pytest -q tests/test_safe_patch.py tests/test_recovery.py tests/test_testguard.py
python -m pytest -q -rs
python -m codeguard.cli recovery-agent --help
python -m codeguard.cli patch-recover --help
python -m scripts.safe_patch_demo
```

The demo creates two temporary projects, prints the fixture and asks for YES
at each approval. The offline model costs nothing. Docker executes baseline,
candidate and post-application tests for each project. The second run deliberately
discards the final successful proof to simulate missing evidence. Approve rollback
to verify exact restoration. FAILED is the expected patch outcome in this case.
Look for APPLICATION VERIFIED and ROLLBACK VERIFIED. Temporary demo files including
backups are deleted at exit. Do not share pins, API keys or unredacted CLI output.

## Operator workflow

From a separate reviewed fixture using the trusted installed CLI, for the
scripts/recovery_demo.py fixture only, a real paid proposal can be requested with

```powershell
python -m codeguard.cli recovery-agent calc.py test_calc.py::test_sum 4 test_calc.py::test_zero "Return the sum of the two integers." --language Hinglish --cloud --apply
```

Review the baseline, cloud request, unified diff, exact escaped bytes including line
endings, absolute path and checks. Reject unexpected prompts. English, Hindi and
Hinglish use the existing language setting. Technical diagnostics remain in English.
Only one root-level two-line arithmetic/comparison function is eligible. The
Recovery 300-second budget includes consent. A final pre-write guard expires
within 30 seconds. Each rollback requires fresh approval within 120 seconds.
Protected checks, image, runner, original and candidate snapshots are bound to the
session. A fresh Docker result must match the verified candidate, including versions.
TestGuard covers the approved Python snapshot, not every repository file.

## Recovery and evidence

If interrupted, stop the original process, inspect the workspace and run
`python -m codeguard.cli patch-recover` from the same fixture using the same account.
Confirm stale-session closure only if the writer has stopped. Original bytes already
present require no rewrite. If the recorded replacement is present, review the
restore prompt. Declining leaves a pending record and blocks new applications.
Changes in target identity, metadata or bytes block automatic restoration. Preserve
newer work and reconcile manually. A missing journal cannot authorize any write.
If Docker cleanup is uncertain, inspect the reported container separately.

The existing private audit directory (normally %LOCALAPPDATA%\CodeGuardAI)
holds a project lock, local HMAC key, pending signed JSON record, session .bak
and signed .receipt. Backup contains original source in plaintext under private ACL.
Keep this directory private and outside version control. Retain until resolved.
Receipt and backup lifetime is independent of SQLite pruning. SQLite records event
kinds only. CLI evidence includes hashes, protected outcomes and backup identifier.
The key cannot protect against an attacker controlling the same user account.

## Boundaries and verification

One CodeGuard writer per project. Same-directory staged replacement uses Windows
FileRenameInfoEx with POSIX replacement semantics, owner/group/DACL comparison,
stream and reparse checks. Unsupported filesystems or metadata fail closed.
Linux uses os.replace and advisory file locks. Do not run editors, watchers or
other writers during application. Final checks cannot eliminate a namespace race
with an unrelated process renaming paths at the exact instant of replacement.
The protocol covers process interruption, not guaranteed power-loss durability.
An abrupt stop can leave a hidden .cg- staging file. Inspect before removal.
No hostile repository or privileged process isolation guarantee.

Linux Python 3.12 verification used unittest with offline provider and simulated
TestGuard results. Actual local backups, replacement, recovery, SQLite events and
restoration exercised. The demo control flow also ran against a fixed arithmetic
fixture adapter. Windows, full pytest, CLI and live Docker require local validation.
