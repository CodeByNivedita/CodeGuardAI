# Supervised repair for small Python projects

Work on a disposable copy of a trusted project. Keep the CodeGuard checkout,
credentials, audit directory and environment outside the target. Review all
source and tests first. Never remove security settings to force eligibility.
Use an independently verified TestGuard image and an interactive terminal.
This flow does not generate trust pins, publish or push.

## Offline exercise

From the CodeGuard checkout run `python -B -m scripts.general_repair_demo`.
The demo writes a temporary warehouse package. A mock worker reports a failure
in the second test. A scripted response changes addition to subtraction.
The demo checks file bytes and the rejection of simulated evidence by the
production reader. Neither Docker nor a model runs. Pass --interactive to
review each simulated step.

## Using the checkout on a different project

From the reviewed project copy in PowerShell, use the trusted checkout and
isolated Python import path. Run only after independent runtime verification.

```powershell
$cg = 'C:\Users\DeLL\CodeGuardAI'
$entry = 'import sys; sys.path.insert(0,sys.argv.pop(1)); from codeguard.cli import app; app()'
& "$cg\.venv\Scripts\python.exe" -I -B -c $entry $cg agent "do diagnose failing tests"
```

Diagnosis needs consent to run isolated tests twice. For a paid proposal,
replace the final quoted request with `"do fix failing tests" --cloud`.
For an independent new run with an apply review, use
`"do apply verified fix for failing tests" --cloud --apply`.
Review the exact outgoing function and literals for private data, then
review each candidate and the final file separately. Decline if uncertain.
A failed post-check can require separate restore consent. Inspect pending
patches with the existing patch-recover workflow. Changed policy hashes may
make older proofs stale. Preserve the historical records.

## Scope

Use 2–33 small ASCII Python files, flat or lowercase packages with empty
__init__.py files. Only README.md, LICENSE and a root .git directory are
allowed as extras. No dependency configuration, caches, plugins, comments,
fixtures or external dependencies. Implementation modules have up to 12
plain functions in 1800 characters, with simple assignments, early guards
and a final four-space return. No calls in implementation expressions.
Test files named test_*.py at root or under tests use direct from-imports
(aliases allowed) and one assertion per zero-argument test, for example
`assert free(10, 3) == 7`. Use small integers, booleans or short simple
strings. Limit the suite to 32 checks.

One assertion must fail twice at the reviewed location with all controls
passing, including another input for that function. The import identifies
a candidate function, not a proven root cause. Only its final return
expression can change. One retry is possible on the same failure.
Passing a finite suite cannot establish correctness on unseen inputs.
Exceptions, ambiguous failures, frameworks and broad multi-file changes
are outside this mode. Existing specialized repair routes remain separate.
