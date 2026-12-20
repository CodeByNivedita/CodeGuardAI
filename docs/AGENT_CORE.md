# Feature 11 · Autonomous Agent Core

Nivedita Kasaudhan · CodeByNivedita/CodeGuardAI · feature/agent-core

## Install and verify

Use the activated Windows PowerShell session with the approved isolated Git test runtime and previously saved independent pins. Start at the clean repository root on feature/agent-core, based on dashboard PR #16 at 4f2bb7f. Keep the ZIP in Downloads.

~~~powershell
if ((git branch --show-current) -ne 'feature/agent-core' -or (git rev-parse HEAD) -ne '4f2bb7f62032d297ece183e84b9d074d0946b638' -or (git status --porcelain)) { throw 'Check branch, base and local edits' }
Expand-Archive -LiteralPath "$HOME\Downloads\CodeGuardAI-Feature11.zip" -DestinationPath . -Force -ErrorAction Stop
npm --prefix dashboard ci
if ($LASTEXITCODE) { throw 'Dependency setup failed' }
npm --prefix dashboard run build
if ($LASTEXITCODE) { throw 'Dashboard build failed' }
python -m pytest -q -rs
git status --short
~~~

Expected Windows result with the same dependencies and test runtime is 1286 passed and one POSIX skip. Inspect all skips. No new dependencies. Never regenerate trusted hashes from the binaries under test.

## Panel demo

Run the existing server with python -m dashboard.server and open its private local link. Keep the link, runtime file and credentials private. Use a trusted Windows project. Choose Agent in the console. No cloud consent is needed for Agent. Ask and Do retain their existing configuration and consent.

| Goal | What to show |
| --- | --- |
| Check which branch I am on and tell me whether my working tree is clean. | Preview the plan and project. Confirm each query separately. Show policy decisions and the final report. |
| Agar branch feature/agent-core hai toh status dikhao | Matching branch leads to a second approval. With uncommitted changes expect Changes present. |
| अगर ब्रांच develop है तो स्थिति बताओ | On feature/agent-core the second query is skipped. No cleanliness claim is made. |
| ब्रांच और स्थिति बताओ | Cancel the second prompt. The first result remains visible. |
| Push my changes | Clarification with no approval or dispatch. |

The conditional example button fills the input only. History shows one session for each attempted query. Review the report before starting another task. Do not share local branch names or paths publicly without checking them first.

## Contracts and limits

- codeguard/modules/agent_core.py exposes plan_goal(text) returning a frozen Plan or None and run_agent(text, controller, *, confirm, emit, clock=monotonic) returning Outcome. The local rule-based planner recognizes a bounded English, Hindi and Hinglish vocabulary. It does not provide general language understanding. Branch names use a conservative ASCII subset and exact case matching. A plan always checks branch first when both checks are requested.
- dashboard/server.py accepts mode agent and text up to 256 characters on the authenticated /turn WebSocket. The server emits activity, detail, done and total fields, existing preview and ticket frames and one final Outcome. The final reason contains the evidence report. The session ID refers to the last attempted action. dashboard/src/main.tsx and style.css render the progress and timeline. Agent data stays separate from Ask history. The timeline is transient.
- Each step uses a fresh 60-second approval and a separate Orchestrator.run_action session. Only the two existing CommandGuard templates are available. Registry, policy, one-use permits, execution and SQLite audit remain independent. A user confirmation cannot override policy. Verify the recorded policy and result before interpreting output. Agent creates no model calls or token spend. Existing Ask and Do budgets remain unchanged.
- At most two distinct actions and a 150-second task deadline checked between operations and before dispatch. No retries. Cancellation or disconnect while awaiting approval prevents that dispatch. An already approved operation can finish under its existing executor timeout. Check history after interruption. No later step runs without another confirmation.
- Detached HEAD, missing audit evidence, inconsistent branches, stderr, redaction, truncation or unfamiliar status formats can yield INCONCLUSIVE. Clean requires the recognized C-locale status summary. Some valid formats, including ahead/behind summaries, may be unresolved. These are point-in-time observations. A repository can change between queries. No snapshot, writes, arbitrary shell, sandbox or repair.
- tests/test_agent_core.py covers goal selection, evidence, audit, budget, concurrency, tickets and WebSocket flow using synthetic execution. Browser verification used a simulated controller. Live Windows checks, review, commit, push, PR and merge remain pending. SandboxGuard is separate.
