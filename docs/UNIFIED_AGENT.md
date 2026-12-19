# One request with CodeGuard

Use the existing trusted Python environment in a reviewed project. Use an
installed build containing this batch when working outside the checkout.
An older installed wheel cannot expose commands added later. In the checkout
use python -B -m codeguard.cli in place of codeguard. No new dependencies.

## Local demonstration

Run these from the source checkout in a standalone process.

```powershell
python -B -m scripts.agent_demo
python -B -m scripts.agent_demo --interactive
```

The first run simulates all four approvals. The second asks for a different
one-time code at each step. Both use a fixed disposable arithmetic fixture,
mock planner and TestGuard replies, real local file checks and temporary
audit records. No API call or Docker run occurs. A separate receipt format
makes the demo proof unacceptable to the production reader. Do not embed
the demo in an application. Its test doubles are process-wide.

## User workflow

Plain questions and explicit Ask requests stay local. For example, in a
supported project run one of the following.

```powershell
codeguard agent "project ka summary batao"
codeguard agent "ask definition: fee"
codeguard agent "ask addition ka bug fix karo"
```

Do requires an interactive terminal. The examples below are independent
requests for a trusted disposable fixture matching TERMINAL_REPAIR.md.
Diagnosis can run Docker after review. Cloud use can incur charges and
requires existing approved settings and separate provider consent. Review
the candidate and any application or rollback prompt before responding.
Never paste a private prompt, session identifier or code into chat.

```powershell
codeguard agent "do जोड़ की जाँच करो"
codeguard agent "do addition ka bug fix karo" --cloud
codeguard agent "do apply the verified fix for addition" --cloud --apply
```

The last command starts a new supervised repair with fresh checks. It cannot
reuse a proposal or old approval. Enter declines. A refusal, invalid token,
project identity mismatch or timeout stops further approvals. Inspect private
history and pending patch state after interruption. No automatic resumption.
Only complete repair phrases from the existing terminal vocabulary are
accepted for Do. No generic shell, Git dispatch or cloud fallback. Keep using
the existing shell for retry or LangGraph suffixes. LangChain retrieval,
Safety Engine and PushGuard behavior is unchanged.

## Historical report

Use the private session ID from an interactive run or local history in the
same trusted project and account.

```powershell
codeguard agent-report SESSION_ID
codeguard agent-report SESSION_ID --json
```

The report omits file contents, paths, IDs, model messages and logs. Local
interactive previews can contain source and filenames. Historical status comes
from the session store. MATCH requires an authenticated ProofGuard receipt,
matching project and current snapshot. PROPOSAL means candidate checks only.
APPLIED means the recorded post-check passed. RESTORED means a failed repair
with original bytes restored. A report exit code of zero indicates a matching
receipt, including RESTORED. The repair itself still reports failure on rollback.
CONFLICT means stale or unavailable scope. INCONCLUSIVE includes diagnosis
without a receipt, cancellation and invalid evidence. A completed session alone
does not establish a verified repair. No fresh tests or publication authority.
Real pinned scanner and integrated Docker remain pending.

Run python -B -m pytest -q -rs tests/test_unified_agent.py tests/test_session_summary.py
and the existing terminal, recovery and proof tests before full regression.
