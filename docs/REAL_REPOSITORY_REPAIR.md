# Feature 24 | Real Repository Repair

Base develop 1274617. Work on feature/real-repository-repair. Use the existing
trusted Windows environment and pinned TestGuard image. No installations or
Git writes are necessary. This feature is for reviewed disposable projects.

## Verify from CodeGuardAI in PowerShell

Run the commands separately. Stop on any failure.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs tests/test_repository_repair.py tests/test_terminal_repair.py tests/test_discovery.py tests/test_recovery.py tests/test_safe_patch.py tests/test_proof_guard.py tests/test_testguard.py
.\.venv\Scripts\python.exe -m pytest -q -rs
git diff --check
.\.venv\Scripts\python.exe -m scripts.repository_demo proposal
.\.venv\Scripts\python.exe -m scripts.repository_demo apply
.\.venv\Scripts\python.exe -m scripts.repository_demo rollback
```

Each demo creates a separate temporary billing package and private audit,
then removes both on exit. Docker is real. The provider is simulated by default.
Follow the four printed shell lines in order. Type each fresh code only after
reviewing its scope. Enter declines. For proposal use the following sequence.

```text
ask Why might discount limit fail?
do discount limit ka bug diagnose karo aur verified fix dikhao
ask Why might discount limit fail?
exit
```

For apply and rollback replace the Do line with
`do apply the verified fix for discount limit`. Review the diff and separate
publication prompt. Rollback deliberately discards a successful fourth Docker
result. Approve restoration separately. Expected markers are PROPOSAL VERIFIED,
APPLIED VERIFIED and RESTORED VERIFIED. After exit type YES to append a newline
to a disposable test and expect STALE PROOF REJECTED. No automatic fallback
to paid calls. Only after deciding to spend, add --live to proposal and review
the exact packet. The live model may propose a different edit or fail.

## Scope and evidence

The original flat workflow remains available. For packages, use Smart Terminal
or discover-repair with a supported goal without the Do prefix. Examples include
`do diagnose discount limit`, `do छूट की सीमा की जाँच करो`,
`do fix shipping fee` and `do late fee ka bug fix karo`. Requests use a
closed vocabulary. Matching uses the discount, shipping or late token in a
directly tested function name. One distinct target must match. Ask provides
static evidence only. Do diagnosis needs TestGuard approval. Proposals and
application need shell --cloud plus separate approvals.

* Up to 33 Python files, 1–8 production modules, lowercase package paths
  one to three directories deep, empty __init__.py in each package. Use
  tests/test_*.py or nested tests with unique basenames. No other project
  inputs beyond README.md, LICENSE and root .git metadata. Hidden or excluded
  trees, pytest hooks, dependency manifests and incomplete captures stop review.
* Each ASCII production module has one function, up to five positional
  arguments, up to four local assignments and a final single line return
  indented four spaces. End with a newline. Use integer expressions,
  comparisons and conditional expressions. One absolute local helper import
  and one assignment calling that leaf helper are allowed. No third-party
  imports, decorators, annotations, comments, dynamic calls or hooks.
* Each test module imports one function and contains plain zero-argument
  test functions with one single-line equality assertion each. Use 2–32
  tests overall and at least two for the target. All collected tests run.
  Exactly one assertion must fail twice in the selected module and every
  control must pass. Failure location identifies a symptom, not proof of cause.
* The provider sees only the reviewed target module, goal, assertion line,
  failure category, integer inputs and expected value, plus failed return
  on retry. The shared budget caps attempts at two. The final return
  expression alone may change. Protected tests and helper bytes are bound
  to the snapshot. Candidate and post-apply checks use fresh isolated Docker.
* Safe Patch binds ancestor identities, backs up the original, replaces
  one file and asks separately before rollback. Use patch-recover from the
  same project if a journal remains. Stop on conflicts and inspect manually.
  Use proof-report SESSION_ID in the same audit context. ProofGuard v2 checks
  content, test configuration, runtime identity and policy. Earlier receipts
  are stale. Historical receipts do not rerun tests or guarantee correctness.

No arbitrary repository support, multi-file edits, automatic installs, Git
publication or dashboard changes. Keep the project quiescent during review.
