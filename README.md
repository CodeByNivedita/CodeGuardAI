# CodeGuard AI

A human-supervised developer agent for Windows. Connect a public GitHub
repository for automatic multi-language static analysis, inspect evidence
and review approval-gated candidate fixes. For eligible Python projects,
TestGuard and ProofGuard support independently authorized runtime repairs.
Ask questions in English, Hindi or Hinglish.

**Local MVP · Live publication blocked**
The offline demo exercises real local routing, file operations and receipt
checks with simulated model replies, worker results and consent.

## Try the demo

From the root of a trusted checkout with its existing Windows environment:

```powershell
.\.venv\Scripts\python.exe -B -m scripts.mvp_demo
```

The demo fixes a subtraction bug in a temporary addition function. It checks
that refused work never reaches the test worker, the protected tests remain
unchanged, and a simulated receipt cannot pass production verification.
It then runs 20 offline cases. Look for **OFFLINE_PASS**. The command does
not install dependencies, start the dashboard or edit your project files.

[Version 2 architecture](docs/V2_ARCHITECTURE.md) ·
[Three-minute walkthrough](docs/MVP_WALKTHROUGH.md) ·
[Readiness and limits](docs/MVP_STATUS.md) ·
[Security design](docs/SECURITY.md)

## Version 2

The dashboard is organised into Workspace, Development and Management groups.
Connect a repository once and every workflow shares it, with the active branch,
commit and runtime readiness shown in a global header.

All six development workflows run through one orchestrator and one lifecycle:

```
IMPORTED → ANALYSING → PLANNING → EDITING → TESTING
   → VERIFIED · CANDIDATE · REPORTED · NO_PATCH · BLOCKED · FAILED
```

Only `VERIFIED` is ever described as a repair, and it requires runtime evidence
bound to the exact diff and commit. A blocked task always shows the action that
clears it.

Source selection is symbol-aware: exact definitions first, then the tests that
exercise them, then ranking. Measure it with

```powershell
.\.venv\Scripts\python.exe -B -m benchmarks.retrieval
```

Durable memory lives beside the audit history in the same private folder. It
keeps hashes, symbol names, line ranges and identifier terms — never file
contents or credentials — and the Agent Memory tab inspects, limits and deletes
it.

## New Windows checkout

Use a trusted source checkout. The project declares Python 3.10+.
The primary development environment is Windows 11 with Python 3.14.
The optional dashboard was exercised with Node 22.19 and npm 10.9.
Review the dependency manifests before installing. The setup commands
below download third-party packages. Skip setup for an existing environment.

```powershell
git clone --branch develop https://github.com/CodeByNivedita/CodeGuardAI.git
Set-Location CodeGuardAI
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -B -m scripts.mvp_demo
```

The installed CLI is available as `.\.venv\Scripts\codeguard.exe`.
The demo, benchmarks and dashboard require the source checkout.
For a wheel build and separate installation check, see
[packaging](docs/MVP_PACKAGING.md). The optional graph extra is documented
in [retry and impact analysis](docs/RETRY_IMPACT.md).

## Ask, diagnose and review

| Request | What happens |
| --- | --- |
| `codeguard agent "project ka summary batao"` | Local repository advice |
| `codeguard agent "ask definition: fee"` | Look for a supported symbol and cite its location |
| `codeguard agent "do जोड़ की जाँच करो"` | Request supervised diagnosis on a supported fixture |
| `codeguard agent "do fix addition" --cloud` | Request a proposal with separate provider and worker reviews |
| `codeguard agent-report SESSION_ID --json` | Read historical session and receipt status |

Examples assume the environment is active. Start with Ask. Run Do only in an
interactive terminal on a reviewed disposable fixture. Real diagnosis requires
approved TestGuard settings. Cloud requests can incur charges. Application
requires explicit apply wording, both cloud and apply flags, and fresh reviews.
A proposal grants no future permission. See [agent usage](docs/UNIFIED_AGENT.md)
and [supported repair scope](docs/TERMINAL_REPAIR.md).

## Architecture

```mermaid
flowchart TD
    A[User request] --> B{Intent}
    B -->|Ask| C[Local repository evidence]
    B -->|Do repair| D[Scope and approval checks]
    D --> E[TestGuard diagnosis]
    E --> F[Reviewed proposal and candidate checks]
    F --> G{Apply approved?}
    G -->|Yes| H[Safe Patch and post-check]
    G -->|No| I[Proposal only]
    H --> J[ProofGuard]
    I --> J
    J --> K[Historical session report]
    K --> L[Agent workspace]
```

The independent Safety Engine evaluates supported Git actions. The planner
cannot issue its own execution permits. TestGuard, provider access, patch
application and rollback retain their own checks. PushGuard previews and
rehearsals cannot publish. A matching receipt describes a historical check
against the observed workspace. It grants no release authority.

## GitHub repository agent dashboard

For first-time setup only, review and install dashboard dependencies.

```powershell
.\.venv\Scripts\python.exe -m pip install -r dashboard/requirements.txt
npm --prefix dashboard ci
npm --prefix dashboard run build
```

Start the built dashboard from the repository root.

```powershell
.\.venv\Scripts\python.exe -B -m dashboard.server
```

Open the private loopback link printed by the server. Keep the URL and
session IDs private. In **Agent Workspace**, enter a public repository URL
and select **Connect & scan**. Download, source parsing, and findings are
automatic. Inspect severity, file/line, source evidence and a suggested diff.
Approved deterministic fixes create a separate candidate; static rechecks
and SHA-256 receipt are recorded. This is not a project runtime test.
See [the GitHub agent guide](docs/GITHUB_AGENT.md) for supported languages,
limits, candidate history and the existing runtime repair workflow.
Select **Agent activity & evidence** to inspect recorded events
or load an offline benchmark report. Demo fixtures are deleted on exit,
so their sessions do not appear in your project history. Stop with Ctrl+C.

## Verification and responsible use

- [Benchmarks](docs/BENCHMARKS.md) explains the 20 cases, failure classes and timing method.
- [Agent workspace](docs/AGENT_WORKSPACE.md) covers the local JSON viewer.
- [ProofGuard](docs/PROOF_GUARD.md) explains evidence scope and stale results.
- [Readiness](docs/READINESS.md) covers independent scanner and image prerequisites.
- [Roadmap](docs/ROADMAP.md) distinguishes the MVP from future work.

Never derive approved trust values from the binary or image under test.
Keep credentials, audit files, private links and raw logs out of commits.
Report suspected security issues privately to the maintainers through an
established private channel. Avoid public disclosures of sensitive details.
