# PushGuard fixture rehearsal (34 and 35)

From a trusted checkout run `python -m scripts.rehearsal_demo` in a separate
interactive terminal. Enter REHEARSE only after reviewing the local simulation.
Any other reply declines. The demo then advances the bare fixture and requires
a block with unchanged local tracking. Nothing is pushed, even in the accept case.

Run `python -m pytest -q -rs tests/test_destination.py tests/test_rehearsal.py`
and the existing PushGuard tests before the full `python -m pytest -q -rs`.

## Boundary

The standalone harness uses trusted Git on PATH for disposable fixture setup.
The harness temporarily mocks the scanner, TestGuard and receipt format within
its own process. Never import it into a running service. The synthetic receipt
cannot satisfy regular candidate verification. Temporary audit files disappear
on cleanup. The bare ref is real local Git data. All transport outcomes are
simulated and no external destination is contacted.

The trusted harness provisions Fixture once outside the candidate project.
Only the fixed disposable origin, sibling target.git, demo branch and strict
bare layout are supported. Never provision from user or repository input.
preflight reads the independent loose ref and checks its commit against the
local base before and after validating candidate evidence. It rejects a
different target identity, unsupported layout or stale tracking. Its internal
failure exceptions must never be logged verbatim. The normal candidate path
still requires the pinned scanner. Tests remain historical. Changes are net
file counts between base and tip. Review source separately before consent.

rehearse prompts in English, Hindi or Hinglish. A separate 60-second monotonic
window includes human review and revalidation. The private HMAC record binds
the nonce, session, target, policy, scenario and candidate evidence. An exclusive
spent file claims the attempt before the final check. Failure burns the attempt.
There is no resume API. A missing result after a claim means unknown. Never
retry automatically. Scenarios accept, reject, timeout and unknown exercise
only local outcome handling. A timeout is modeled, not a network timeout.

Assumes a trusted installation, audit account, clock and filesystem with
exclusive creation. HMAC sidecars cannot prevent rollback of all private
state. Reads are point observations, not a remote lock or compare-and-swap.
No live scanner, Docker, remote service, credential, branch protection or CI
verification is implied. Existing push restrictions remain in force.
