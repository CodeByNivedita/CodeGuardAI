# CG-15 local simulation review

Use the trusted disposable setup in REHEARSAL.md. Run
`python -B -m scripts.outcome_demo` in a separate process for an offline
demonstration with mock consent, scanner and tests. It checks that a simulated
candidate receipt fails the production format check. For manual review use
`python -B -m scripts.rehearsal_demo`. Temporary fixtures disappear on exit.
Neither demo establishes scanner or Docker readiness.

## Before consent

The outgoing scope is the independently observed demo base through the committed
tip. The index must match the tip. Unstaged files are outside scope. The review
shows fixed filename categories with net additions, deletions and modifications
in that order. A rename can count as deletion plus addition. Intermediate count
excludes both endpoints. A zero net diff can still contain scanned intermediate
changes. Counts cannot explain semantics. Review source privately before consent.
Tests refer only to the selected historical checks. No new tests run on approval.

Keep the displayed Attempt identifier locally. It is a random lookup label,
separate from the approval nonce and candidate session. Only interactive
REHEARSE within the existing 60-second window permits one simulation.
The plan binds counts and categories, and the approval binds the localized
summary. Preflight and summary are checked again after exclusive claim.
The destination and rehearsal source hashes change the plan binding. Existing
candidate and repair policies are unchanged. Old v1 attempts lack this lookup
contract and cannot be imported or resumed.

## After interruption

In a trusted harness retaining the original private store, provisioned Fixture,
candidate session, attempt label and expected scenario, use

```python
from codeguard.verification.rehearsal import outcome, describe
status = outcome(store, target, sid, attempt, scenario)
print(describe(status, "Hinglish"))
```

Use English, Hindi or Hinglish. Retain the original target identity independently.
Never reconstruct it from untrusted input. The reader accepts no file path,
does not enumerate attempts and does not initialize a store. Keep identifiers,
prompts, private records and keys out of chat. The caller must retain the audit
folder separately from disposable demos if historical review is required.

| Code | Interpretation |
| --- | --- |
| SIMULATED_ACCEPTED | Authenticated simulated acceptance only |
| SIMULATED_REJECTED | Authenticated simulated rejection only |
| SIMULATED_TIMEOUT | Recorded timeout scenario with UNKNOWN result |
| UNKNOWN | Recorded uncertainty or valid spent claim without a result, including a failed final check |
| UNCLAIMED | Valid approval with no observed claim or result artifacts |
| INVALID | Missing approval, conflicting, malformed, unsupported or unverifiable evidence |

A declined prompt writes no approval. A torn claim or partial result is invalid.
An orphan result key after claim cannot establish success. Treat all claims as
spent. No cleanup, retry, grant restoration or publication is available.
A changed summary vocabulary may invalidate historical review. No current
readiness, target freshness or real outcome follows from any result.

Assume an uncompromised installation, private local account, stable filesystem
with exclusive creation and trusted parents. Two matching observations are
point checks only. They cannot prevent concurrent replacement, deletion,
rollback of records and keys or forgery by the audit account. Never use a ref
to infer an outcome. Real pinned Gitleaks and integrated Docker remain pending.

Run `python -m pytest -q -rs tests/test_change_review.py tests/test_rehearsal_outcome.py`
and the full regression with live opt-ins disabled.
