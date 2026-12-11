# CodeGuard AI -> Technical Architecture

| Field | Value |
|---|---|
| Version | 1.0 |
| Status | Proposed design; not implemented or security-tested |
| Requirements baseline | PRD.md v1.0 (CG-01–CG-25) |
| Project owner | Nivedita Kasaudhan |
| Development environment | VS Code, Windows 11 / PowerShell |
| Runtime | Python 3.11+, local CLI; Linux Docker worker for supported workloads |

## 1. Architecture goals and decisions

CodeGuard turns natural language intent into bounded, independently authorized developer workflows. It is a modular monolith, not a microservice platform. The CLI process owns orchestration and local storage; isolated workers execute untrusted project code. A separate trusted release adapter handles approved Git operations. No web server is necessary for the MVP.

- Windows first host, Python first target projects; JavaScript/TypeScript and other hosts follow later.
- One configurable OpenAI-compatible LLM adapter initially; no LLM dependency in Phase 1.
- Typed operations rather than arbitrary shell strings. Unknown operations fail closed.
- `ask` is suggestion only; `do` plans and executes supported, authorized actions.
- Local-first persistence; explicit consent and redaction before cloud context transfer.
- Failures, ambiguity, missing verification and stale snapshots must never be labeled successful.

## 2. System context and component architecture

```mermaid
flowchart TD
    U[Developer / VS Code terminal] --> CLI[Typer CLI / Rich]
    CLI --> O[Deterministic orchestrator]
    O --> C[Read-only context adapters]
    O --> P[Intent planner]
    P --> L[LLM provider adapter]
    P -. advanced .-> M[Verified repair memory]
    P --> V[Typed schema validator]
    V --> R[Trusted action registry]
    R --> S[Policy and approval engine]
    S -->|Deny| F[Failure report]
    S -->|Permit| E[Execution dispatcher]
    E --> H[Restricted host metadata adapter]
    E --> W[Isolated Docker worker]
    W --> T[Independent verification runner]
    T -->|Failure within budget| O
    T -->|Passed| Q[Evidence and snapshot gate]
    Q --> A[Approved patch or release adapter]
    A --> G[Git / authorized remote]
    O --> D[(Local SQLite audit store)]
    Q --> D
```

The arrows describe logical dependencies, not unrestricted access. The planner cannot call the executor, mutate the registry, issue approval tokens, write verifier records or access Git credentials. Host metadata reads and release operations use dedicated adapters, not the general worker.

## 3. Layers and dependency rules

| Layer | Responsibility | May depend on |
|---|---|---|
| CLI | Parse arguments, render output, collect approvals | Application interfaces, schemas |
| Core | Session lifecycle, planning, dispatch, budgets | Ports/interfaces, schemas |
| Domain schemas | Actions, plans, decisions, results, evidence | Standard library, Pydantic |
| Security | Registry, validation, policy decisions, approval binding | Schemas, trusted configuration |
| Execution | Dispatch approved actions to adapters | Schemas, security authorization interface |
| Sandbox / verification | Snapshots, workers, protected checks | Execution ports, schemas |
| Integrations | LLM, Git, scanner, telemetry adapters | Schemas and respective ports |
| Storage | SQLite, artifact records, advanced vector index | Schemas |
| Modules | CommandGuard, SafeFix and other use cases | Core interfaces; never direct shell execution |

Composition root in `cli.py` (later `bootstrap.py`) constructs adapters and injects them into the orchestrator. Avoid circular imports and direct module to module calls; exchange typed data through the orchestrator. Keep policy outside prompts and model output.

## 4. Repository layout -> create only Phase 1 files first

```text
CodeGuard-AI/
├── PRD.md
├── README.md
├── pyproject.toml
├── .gitignore
├── docs/
│   ├── ARCHITECTURE.md
│   ├── SECURITY.md                 # next design document
│   └── ROADMAP.md                  # next planning document
├── config/
│   └── safety.example.json
├── codeguard/
│   ├── __init__.py
│   ├── cli.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── context.py
│   │   └── orchestrator.py
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── actions.py
│   │   └── results.py
│   ├── security/
│   │   ├── __init__.py
│   │   ├── registry.py
│   │   └── policy.py
│   ├── execution/
│   │   ├── __init__.py
│   │   └── executor.py
│   └── storage/
│       ├── __init__.py
│       └── history.py
└── tests/
    ├── test_policy.py
    ├── test_executor.py
    └── test_cli.py
```

Add packages in their implementation phases: `llm/` (provider, planner, router), `modules/` (use cases), `sandbox/` (snapshot, worker, rollback), `verification/` (runner, evidence), `analysis/` (AST, API contracts), `integrations/` (Git, Gitleaks, GitHub), `memory/` (retrieval, embeddings), `benchmarks/`. Add `tests/security/`, `tests/integration/` and `tests/e2e/` as the system grows. Keep runtime DB, credentials, logs and sandbox artifacts outside source repositories. Use this flat package layout consistently with PRD v1.0.

## 5. Core contracts and proposed Python interfaces

All interfaces below are specifications, not executable implementations. Use Pydantic strict models (`extra='forbid'`), discriminated operation unions, size limits, schema versions and immutable validated action values. Do not let provider-supplied fields determine authorization.

| Contract | Essential fields |
|---|---|
| ProjectContext | project_id, canonical_root, OS, shell or unknown, language, available_tools, Git state |
| ActionRequest | schema_version, action_id, operation, operation-specific parameters, expected_postcondition |
| Plan | session_id, project_id, ordered actions, dependencies, base_snapshot_id, objective |
| ResolvedAction | action_id, trusted adapter_id, validated arguments, canonical scope, action_digest |
| PolicyDecision | ALLOW / REQUIRE_APPROVAL / DENY, rule_id, explanation, policy_hash |
| Approval | action_digest, project scope, policy_hash, snapshot hash where relevant, expiry, nonce |
| ExecutionResult | action_id, exit_code or null, redacted stdout/stderr, duration_ms, timed_out, status |
| VerificationResult | base/candidate hashes, checks, outcomes, expected failure, status |
| Evidence | schema_version, session_id, artifact digests, check digests, policy and approval refs, environment |

```python
# Proposed interfaces (illustrative; implementations added by phase)
from typing import Protocol

class ContextProvider(Protocol):
    def inspect(self, project_root: str) -> 'ProjectContext': ...

class ActionRegistry(Protocol):
    def resolve(self, request: 'ActionRequest', ctx: 'ProjectContext') -> 'ResolvedAction': ...

class PolicyEngine(Protocol):
    def evaluate(self, action: 'ResolvedAction', ctx: 'ProjectContext') -> 'PolicyDecision': ...

class Executor(Protocol):
    def execute(self, action: 'ResolvedAction', permit: 'ExecutionPermit') -> 'ExecutionResult': ...

class Planner(Protocol):
    def propose(self, objective: str, ctx: 'ProjectContext') -> 'Plan': ...

class Verifier(Protocol):
    def verify(self, candidate: 'Candidate', checks: 'CheckSet') -> 'VerificationResult': ...

class HistoryStore(Protocol):
    def append_event(self, event: 'AuditEvent') -> None: ...
```

An execution permit is issued by the trusted authorization service only after a fresh decision and any required approval. Executor checks the permit and action binding; do not accept a boolean `approved` supplied by an LLM or the CLI caller. Internal trust relies on process separation for untrusted code, not Python type hints alone.

### Example action

```json
{
  "schema_version":1,
  "action_id":"a1",
  "operation":"create_branch",
  "parameters":{"name": "development"},
  "expected_postcondition":{"kind":"current_branch","value":"development"}
}
```

Registry validates the branch name and constructs `git switch -c development` from trusted code. This mutation is not a Phase 1 supported action. Verify branch state with a separate read-only adapter after authorized execution. Expected postconditions are typed and registry-validated, never arbitrary model-supplied scripts.

## 6. Phase 1 foundation: exact responsibilities

| File | Proposed public functions/classes | Responsibility |
|---|---|---|
| cli.py | app, init, doctor, run, policy, history | CLI argument parsing and output; no direct subprocess calls |
| core/context.py | inspect_context(), discover_repo() | Detect OS, tools, root and manifests; report uncertain shell honestly |
| core/orchestrator.py | run_action(), initialize_project() | Resolve, authorize, dispatch, audit, map final exit status |
| schemas/actions.py | ActionRequest, supported parameter models | Reject unknown or malformed requests |
| schemas/results.py | PolicyDecision, ExecutionResult, SessionStatus | Stable typed outputs |
| security/registry.py | resolve(), parse_supported_argv() | Exact supported operation/argument mappings |
| security/policy.py | evaluate(), issue_permit() | Default deny; enforce trusted root, policy and permit binding |
| execution/executor.py | execute() | Bounded execution of approved read-only adapters only |
| storage/history.py | migrate(), append_event(), list_sessions() | Redacted SQLite history and transactional writes |

### Phase 1 supported surface

`init`, `doctor`, `policy`, `history`, and `run -- git status`, `run -- git branch --show-current`. Project inventory may be implemented as a bounded internal filesystem adapter. Git operations use exact approved argument templates and a trusted absolute executable. Disable optional Git locks, external helpers/pagers and untrusted configuration mechanisms as appropriate; inspect and reject unsupported repository configuration. Read-only Git behavior must be validated in security tests. Do not execute arbitrary repository commands or scripts on the host. No Docker or LLM is required yet.

```mermaid
sequenceDiagram
    participant U as User
    participant C as CLI
    participant O as Orchestrator
    participant P as Policy/Registry
    participant E as Executor
    participant D as History
    U->>C: codeguard run -- git status
    C->>O: Typed supported request
    O->>P: Resolve and evaluate
    alt Denied
        P-->>O: DENY
        O->>D: Record denial
        O-->>C: Exit 3, no execution
    else Allowed
        P-->>O: Bound permit
        O->>E: Execute resolved action + permit
        E-->>O: Structured result
        O->>D: Record redacted result
        O-->>C: Render outcome and exit code
    end
```

Executor uses explicit argv with `shell=False`, sanitized environment, fixed canonical cwd, bounded output and timeout. Use process groups or Windows Job Objects where available for tree termination; test limitations. Reject unsafe shell syntax, batch-script execution and unknown executable paths. Do not claim subprocess alone is a sandbox.

## 7. CommandGuard and natural language workflow

`ask` collects minimal authorized context, calls the planner, validates proposed actions and displays a command explanation with risks. It cannot dispatch mutating actions. `do` creates a dependency-ordered plan, previews it, checks each action immediately before execution, validates postconditions and stops/replans on unexpected state. `shell` is a REPL over these operations, not a raw shell escape.

```mermaid
flowchart LR
    I[English / Hindi / Hinglish] --> C[Context]
    C --> P[Rule or LLM planner]
    P --> V[Schema + registry]
    V --> A{Mode}
    A -->|ask| X[Explain only]
    A -->|do| S[Policy + approval]
    S --> E[Execute supported action]
    E --> Q[Verify postcondition]
    Q -->|Failure| F[Stop or bounded repair]
```

Examples: `show current branch` maps to `git_current_branch`; `create a virtual environment` maps to `create_venv` when supported. Package installation requires approval and isolation. Ambiguous deletion or release targets require clarification. Provider output is untrusted; prompt injection in source/logs cannot grant capabilities. Use fake provider fixtures for tests. Provider failures produce explicit errors, not raw-shell fallback.

## 8. Session state machine and failure semantics

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> PLANNED
    PLANNED --> VALIDATED
    VALIDATED --> AWAITING_APPROVAL
    VALIDATED --> EXECUTING
    VALIDATED --> DENIED
    AWAITING_APPROVAL --> EXECUTING
    AWAITING_APPROVAL --> CANCELLED
    EXECUTING --> VERIFYING
    EXECUTING --> FAILED
    VERIFYING --> VERIFIED
    VERIFYING --> PLANNED: bounded retry
    VERIFYING --> INCONCLUSIVE
    VERIFYING --> BUDGET_EXHAUSTED
    VERIFIED --> APPLIED
    VERIFIED --> RELEASED
    VERIFIED --> CONFLICT
```

Additional failure/cancellation transitions are allowed from active states as appropriate. Read-only operations finish with verified postconditions without requiring APPLIED or RELEASED. `ask` finishes as a successful suggestion, not VERIFIED repair. Record each state transition transactionally. On process interruption, mark unfinished sessions interrupted/inconclusive on recovery; never resume mutations automatically. Exit codes follow PRD: 0 success, 1 failure/inconclusive, 2 invalid input, 3 denied, 4 approval declined, 5 budget exhausted, 6 stale/conflict.

Budget controller uses monotonic deadlines, max three repair candidates, token allowance, cost estimate and bounded provider output. Reserve worst-case estimated cost before each call, account for provider-reported usage when available, and stop if pricing/usage is unknown under strict budget mode. Remote billing cannot be guaranteed exactly; disclose estimation limits.

## 9. SandboxGuard, SafeFix and TestGuard

### Isolation and snapshots

1. Register canonical project root and capture approved source snapshot, including explicitly selected uncommitted/untracked files. Git worktree alone omits dirty edits; build a deliberate overlay or reject unsupported dirty state.
2. Exclude secrets, external symlinks/reparse points, runtime databases and unrelated files. Hash file content, relative paths and relevant modes; record base commit and configuration. Reject unsafe paths and unsupported file types.
3. Prepare isolated copies, not writable host bind mounts. Run supported Python workloads in non-root containers with no Docker socket, no host credentials, dropped capabilities, restricted network, CPU/memory/process/time limits and bounded output. Pin image identity. Installation network exceptions require explicit authorization and controlled dependency sources.
4. Protect verifier-owned test files, runner, result collector and policy from fixer modifications. Run verification in a fresh worker with candidate files and read-only protected checks; do not trust test stdout alone.
5. Extract only permitted patch artifacts. Reject path traversal, binary/oversized changes and out-of-scope edits. Compare current host snapshot before application; stop on stale state or concurrent modification. Preserve unrelated user edits.

Containers reduce risk but are not a complete hostile-code security boundary. Windows host path handling, Docker configuration and Linux workload compatibility must be tested. Do not enable sandbox workloads if isolation prerequisites fail.

### Repair lifecycle

```mermaid
flowchart TD
    A[Captured failure] --> B[Classify + reproduce on base]
    B --> C[Create protected regression check]
    C --> D{Fails for expected reason?}
    D -->|No| X[Inconclusive]
    D -->|Yes| E[Propose minimal patch]
    E --> F[Apply in isolated candidate]
    F --> G[Fresh independent verification]
    G --> H{Required checks pass?}
    H -->|No, budget remains| E
    H -->|No, budget exhausted| Y[Discard candidate and report]
    H -->|Yes| I[Hash-bound evidence]
    I --> J[Review and approval]
    J --> K{Base still matches?}
    K -->|No| Z[Conflict, no apply]
    K -->|Yes| L[Apply authorized patch]
```

Setup failures may use a reproducible command and environment postcondition rather than unit tests. Compare baseline and candidate with identical checks/configuration; reject unexpected skips, missing reports, weakened tests and new regressions. Existing unrelated failures are reported; required failures prevent VERIFIED status. The advanced Breaker role generates edge cases, but protected verifier owns acceptance. Testing is evidence, not mathematical proof of correctness.

Rollback records CodeGuard's own patch, before/after digests and transaction journal. Reverse only when the affected files still match expected state; stop on conflict. Never use blanket `git reset --hard` or delete developer changes. Multi-file host apply is journaled, not assumed atomic across crashes.

## 10. ProofGuard and PushGuard

Evidence binds base and candidate tree digests, patch digest, protected test/config digests, worker image identity, test outcomes, scanner version/config, policy digest, approval references and usage. Serialize deterministically with a versioned canonical format. Store artifacts separately from mutable model workspaces. MVP local hashes detect mismatches against a trusted record; signatures and independent CI verification are advanced. Hashes alone do not prevent malicious rewriting of all local evidence.

Release sequence:

1. Resolve explicitly selected remote and branch; obtain remote reference using trusted adapter and scoped credential access.
2. Determine intended commit range and final tree. Review actual diff, README suggestions and commit message. Never silently stage unrelated files.
3. Build/verify exact candidate, scan staged/final tree and every intended outgoing commit with sensitive-path rules and Gitleaks. Scanner failure or unavailable required scan blocks release; redact findings.
4. Display candidate commit/tree, target, evidence status and diff; request binding approval. Recheck exact candidate, policy, remote target and evidence before push.
5. Push only explicit approved refspec; no force push, no automatic destructive conflict recovery. Respect branch protections. If remote diverges/rejects, report conflict. Verify remote result; ambiguous network outcome requires read-only reconciliation before any retry.

Git hooks, helpers and remote transports are executable trust surfaces: use trusted configuration and a restricted release adapter with only required credentials and destinations. Do not give sandbox/LLM access to those credentials. Documentation changes must be reverified as part of final candidate. PR creation can be preferred where protected branches require it.

## 11. Advanced modules

| Module | Architecture | Acceptance boundary |
|---|---|---|
| MemoryGuard | Error fingerprint + SQLite exact lookup + optional local FAISS embeddings; context/version metadata; retrieve top candidates | Never reuse patch without current independent verification; redact sensitive data; user can delete records/index |
| Model Router | Rule engine → verified memory → permitted small/advanced LLM or local model | Privacy and budget policy override model selection; no silent cloud fallback |
| ImpactGuard | Python AST, manifest imports, OpenAPI contract comparison; later Tree-sitter/NetworkX | Report uncertain/dynamic dependencies and unsupported languages rather than claim exhaustive prediction |
| SyncGuard | Explicit repository links, per-repo snapshots, contract graph, isolated coordinated patches and integration tests | All local checks pass before remote operations; journal partial PR/push outcomes; no true cross-repo atomicity |
| RecoverGuard | Opt-in telemetry adapter, health rules, incident state machine, approved rollback/repair | No silent production mutation; redact telemetry; bounded retries and authorized targets |

SyncGuard uses a transaction ID and per-repository states PREPARED, VERIFIED, APPROVED, PR_CREATED, FAILED or RECOVERY_REQUIRED. Prepare/verify all candidates first, then publish coordinated branches/PRs. On partial remote failure, record actual remote state and propose compensating operations for approval; do not claim remote rollback is guaranteed.

## 12. Security boundaries and policy model

| Trust zone | Allowed capabilities | Forbidden by default |
|---|---|---|
| LLM/provider | Minimal consented context, typed proposals | Credentials, direct filesystem/shell, approvals |
| Trusted controller | Registry, policy, orchestration, audit | Arbitrary unvalidated actions |
| Host metadata adapter | Scoped, bounded read-only inspection | Arbitrary project execution |
| Untrusted worker | Approved isolated project copy, bounded resources | Host writes, credentials, unrestricted network |
| Independent verifier | Protected checks, candidate inspection, evidence | Fixer write access to verification controls |
| Release adapter | Explicit approved patch/refspec and scoped credentials | Force push, arbitrary remote/destination |

Default-deny operation registry. Validate parameters and paths (including Windows case normalization, junctions, traversal and symlinks); prevent path races by isolation or safe file handles where applicable. Protected policy and approval records reside outside model-writable trees. User project config may narrow permissions, not override hard denies. Redact secrets before logs, model payloads and evidence. Unknown data classification or unavailable required control fails closed for sensitive actions. Threat model and adversarial test catalog belong in SECURITY.md.

## 13. Storage design

Use SQLite with schema migrations, foreign keys enabled, parameterized queries and transaction boundaries. One controller writer per active project; use project lock and DB constraints to prevent conflicting concurrent sessions. Default location on Windows: `%LOCALAPPDATA%/CodeGuard/` (resolve using platform-aware path API). Store credentials in OS credential store or runtime environment, never in database. Restrict local artifact permissions and retention; provide deletion controls.

```mermaid
erDiagram
    PROJECTS ||--o{ SESSIONS : owns
    SESSIONS ||--o{ ACTIONS : contains
    ACTIONS ||--o{ EXECUTIONS : attempts
    EXECUTIONS ||--o{ ERRORS : records
    SESSIONS ||--o{ EVIDENCE : produces
    SESSIONS ||--o{ USAGE : accounts
    SESSIONS ||--o{ EVENTS : logs
```

| Table | Fields (proposed) |
|---|---|
| projects | id PK, canonical_root UNIQUE, language, config_hash |
| sessions | id PK, project_id FK, intent_redacted, status, created_at, updated_at |
| actions | id PK, session_id FK, operation, action_digest, decision, approval_ref |
| executions | id PK, action_id FK, exit_code nullable, duration_ms, timed_out, redacted_output |
| errors | id PK, execution_id FK, fingerprint, error_type |
| evidence | id PK, session_id FK, base_hash, candidate_hash, test_config_hash, artifact_ref, status |
| usage | id PK, session_id FK, provider, model, tokens, estimated_cost, actual_cost nullable |
| events | id PK, session_id FK, sequence, type, timestamp, payload_redacted |

Advanced: fixes, links, transactions tables and vector index keyed by fix ID. Store large artifacts outside DB with content digests and validated paths. Avoid raw logs by default; apply output limits and retention. Database migrations are versioned and tested against previous schema.

## 14. CLI and configuration contracts

| Command | Implementation phase |
|---|---|
| init, doctor, run, policy, history | 1 |
| ask, do, shell | 2 |
| isolated execution adapter | 3 |
| fix, fix --dry-run, test, rollback | 4 |
| scan, push, report | 5 |
| memory, impact | 7 |
| link, sync | 8 |
| watch | 9 |

`fix --dry-run` may inspect and propose; no project edits or test execution. Standard outputs support no-color mode and optional structured JSON with redaction. Unknown commands and unavailable phase features give explicit errors. No implicit execution after `ask`.

Configuration precedence: hard security defaults > trusted user policy restrictions > project preferences (may only narrow security) > CLI preferences (cannot weaken safety). Validate versioned config and reject invalid values. Default repair attempts 3; time, token and estimated spending limits configurable. Network off for project workers by default. Provider network and release access are separate authorized capabilities.

## 15. Tests and requirement traceability

| Phase / requirements | Required test evidence |
|---|---|
| Foundation CG-01,04–06,17 | CLI fixtures, exact allowlist, forbidden args, denied action never reaches executor, timeout, redaction, DB persistence, doctor no writes |
| CommandGuard CG-02–03 | Mock LLM valid/invalid output, multilingual intent cases, ask no mutation, do approval, ambiguous target |
| Isolation CG-07,12 | Dirty workspace preservation, traversal/reparse-point fixtures, resource limits, stale apply, conflict-safe rollback |
| Repair CG-08–11 | Reproduction fails for expected reason, protected checks, false success, retry and cost stop, seeded bugs |
| Release CG-13–16 | Synthetic staged/outgoing secrets, missing scanner, wrong remote, stale approval, tampered candidate, rejected push |
| Intelligence CG-18–20,23–24 | Retrieval revalidation, privacy routing, contract fixtures, hidden tests, signature verification |
| Sync CG-21–22 | Linked scope, integration failure, partial remote operations, recovery journal |
| Recovery CG-25 | Simulated health incidents, authorization, no unauthorized production mutation |

Use `pytest` unit tests with fake adapters, temporary Git repositories for integration, container integration only when prerequisites available, and disposable test remotes for release tests. Never run destructive security fixtures on a real user project. CodeGuardBench begins with 20 cases and expands to 100+; report held-out success, false verification, cost, latency, abstentions and security suite scope. PRD targets are not measured results.

## 16. Implementation gates

| Phase | Deliverable | Exit gate |
|---|---|---|
| 0 | PRD, architecture, SECURITY.md, ROADMAP.md | Review contracts and threat model |
| 1 | CLI, context, registry, policy, restricted executor, SQLite | Read-only demo works; deny and failure tests pass |
| 2 | One LLM adapter, ask/do/shell | Typed outputs, no unsafe dispatch, supported intents pass |
| 3 | Sandbox snapshots and worker | Isolation and dirty-workspace tests pass |
| 4 | SafeFix, TestGuard, rollback | Seeded bugs reproduce and verify; failures preserve files |
| 5 | ProofGuard, PushGuard | Exact evidence and release checks block stale/secret cases |
| 6 | MVP release | End-to-end tests, benchmark and package docs |
| 7 | Memory, routing, JS/TS, impact, advanced verification | Held-out measured improvement |
| 8 | SyncGuard | Multi-repo integration and partial-failure recovery |
| 9 | RecoverGuard | Authorized incident simulation |

## 17. VS Code first milestone

Create only Phase 1 structure after reviewing SECURITY.md. In the project root (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install typer rich pydantic pytest
```

After creating `pyproject.toml` with package metadata, dependencies and `[project.scripts] codeguard = "codeguard.cli:app"`:

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\codeguard.exe doctor
.\.venv\Scripts\codeguard.exe run -- git status
```

These commands are setup instructions, not evidence of an existing implementation. Pin compatible dependencies after testing. Add .venv, .env, caches and local artifacts to .gitignore. Select `.venv` as VS Code's Python interpreter. Phase 1 demonstration must deny `codeguard run -- git push --force` without executing Git push.

## 18. Design risks and open decisions

- Docker availability and Windows/Linux compatibility: verify with a small Python fixture before enabling arbitrary project execution.
- Host Git hardening: review configuration, hooks, helpers and executable trust in SECURITY.md before allowing Git operations beyond restricted metadata.
- Snapshot race and crash recovery: implement locking/journaling and adversarial tests; no promise of atomic host edits or cross-repository release.
- Independent verification: protected tests can still be incomplete; report limits and use held-out cases.
- Provider model, exact package versions, signing-key design and telemetry adapters are intentionally deferred until relevant phases.
- Market uniqueness, cost savings and repair success remain unverified; validate with benchmark results rather than feature count.

## 19. Next action

Place this file at `docs/ARCHITECTURE.md` alongside root `PRD.md`. Review the proposed interfaces and platform decisions. Next author `docs/SECURITY.md` (threat model, operation allowlist, approval and isolation controls), then `docs/ROADMAP.md`. Implement Phase 1 before introducing any LLM or arbitrary project execution.
