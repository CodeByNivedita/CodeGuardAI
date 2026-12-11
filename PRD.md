# CodeGuard AI — Product Requirements Document

| Field | Value |
|---|---|
| Product | CodeGuard AI |
| Tagline | You describe. It executes. Safety verifies. |
| Document version | 1.0 |
| Status | Proposed requirements — implementation not started |
| Author / project owner | Arman Hasan |
| Development environment | VS Code |
| Product type | Local-first, open-source developer CLI |
| Initial platform | Windows 11 + PowerShell; Linux/macOS compatibility later |
| Initial project support | Python; JavaScript/TypeScript in a later increment |

## 1. Executive summary

CodeGuard AI is a natural language driven developer automation CLI that converts developer intent into structured, policy checked actions. It diagnoses errors, proposes and verifies repairs in isolated workspaces, and prepares safe Git releases.Its central principle is that an LLM may propose an action, but only an independent policy and execution layer may authorize and perform it.

The product differentiates itself through a combination of verified execution, protected regression tests, reusable verified repair memory, coordinated cross repo changes and tamper evident evidence. These are proposed differentiators, not claims of market-first invention or measured superiority.

## 2. Problem statement

Developers spend time recalling shell commands, installing dependencies, debugging failures, writing regression tests, updating documentation and managing Git releases. AI generated commands and patches may be incorrect, unsafe, incompatible with related repositories or falsely reported as successful. Existing workflows can also expose credentials, overwrite local changes or consume an uncontrolled API budget.

CodeGuard should reduce this repetitive work while preserving developer control and making every consequential action auditable.

## 3. Users and use cases

| Persona | Primary need |
|---|---|
| Student / beginner | Translate English, Hindi or Hinglish(Hindi+English) into correct commands and understand them. |
| Individual developer | Diagnose setup and runtime failures and verify fixes without damaging work. |
| Full-stack developer | Identify API changes and keep frontend, backend and docs compatible. |
| Software team | Enforce release policies, scan secrets and review evidence before accepting AI patches. |

### Example journeys

1. A user asks `codeguard ask "show my current branch"`. CodeGuard proposes `git branch --show-current`, explains it and does not execute anything.
2. A user requests `codeguard do "create a virtual environment and install dependencies"`. CodeGuard inspects the project, presents the plan and requests approval for installation. It verifies the environment afterward.
3. A Python app crashes. `codeguard run -- python app.py` captures the failure; `codeguard fix` reproduces it in isolation, proposes a patch, reruns protected tests and presents a verified diff for approval.
4. A backend endpoint changes. In the advanced release, CodeGuard detects the contract change, prepares patches for registered consumers and runs integration tests before creating coordinated pull requests.
5. A developer accidentally stages `.env`. PushGuard blocks the release and explains how to remove the secret safely, without printing its value.

## 4. Goals, scope and non-goals

### Goals

- Support English, Hindi and Hinglish intent input, with OS aware command generation.
- Reduce manual debugging through bounded, test-driven repair.
- Preserve original files and uncommitted user changes.
- Independently verify actual outcomes rather than trust model assertions.
- Prevent unauthorized command execution, data access and detected secret leaks.
- Track API cost, retries, execution time and evidence for every session.
- Support multiple model providers through a stable interface in later releases.

### MVP (v0.1–v1.0)

- Python projects with Git, Windows/PowerShell host and a Linux container for supported Python workloads.
- CLI, environment discovery, structured actions, policy checks and audit history.
- Natural-language command generation with one configurable LLM provider.
- Isolated execution, error capture, minimal patch proposal and regression verification.
- Secret scanning, documentation suggestions and authorized Git push to an explicitly selected remote/branch.
- Evidence report linked to the verified source snapshot.

### Advanced release (v2+)

Verified fix memory/RAG, multi-provider routing, JavaScript/TypeScript support, AST and API contract analysis, cross-repository coordination, adversarial testing, signed evidence and deployment monitoring.

### Non-goals

- Unrestricted AI shell access, automatic administrator escalation or arbitrary computer control.
- Guaranteed repair of all software bugs or proof of complete correctness/security.
- Silent production deployment, database resets or destructive Git operations.
- True atomic Git pushes across independent repositories.
- A web dashboard or model training in the first MVP.

## 5. Product interface and command contract

| Command | Behavior | Release |
|---|---|---|
| `codeguard init` | Register repository and create project settings; no secrets in repository. | Foundation |
| `codeguard doctor` | Read-only OS, shell, tool, Git and sandbox diagnostics. | Foundation |
| `codeguard run -- <args>` | Run a supported command through the policy/execution layer. | Foundation |
| `codeguard policy` | Display effective policies and restrictions. | Foundation |
| `codeguard history` | Show redacted local session history. | Foundation |
| `codeguard ask "..."` | Propose and explain commands; never execute. | MVP |
| `codeguard do "..."` | Produce a multi-step plan; execute only authorized actions. | MVP |
| `codeguard shell` | Interactive natural-language REPL, not unrestricted host shell. | MVP |
| `codeguard fix` | Repair a captured failure in isolation; request approval before applying. | MVP |
| `codeguard fix --dry-run` | Inspect and propose repair; no project edits or test execution. | MVP |
| `codeguard test` | Execute configured verification checks in isolation. | MVP |
| `codeguard scan` | Scan selected workspace, staged content and intended outgoing commits. | MVP |
| `codeguard push` | Verify exact release candidate, scan secrets and request authorization. | MVP |
| `codeguard report` | Display evidence and verification status. | MVP |
| `codeguard rollback` | Revert only recorded CodeGuard changes when safe; otherwise report conflict. | MVP |
| `codeguard memory` | Inspect or clear stored repair records. | Advanced |
| `codeguard impact` | Report affected symbols, contracts and consumers. | Advanced |
| `codeguard link <path>` | Explicitly register a related repository. | Advanced |
| `codeguard sync` | Prepare and verify coordinated changes. | Advanced |
| `codeguard watch` | Monitor explicitly configured deployment health. | Advanced |

Exit codes: 0 success; 1 execution/verification failure; 2 invalid input; 3 policy denied; 4 approval declined; 5 budget exhausted; 6 conflict or stale snapshot. No failed or incomplete operation may report success.

## 6. System architecture

```mermaid
flowchart TD
    U[Developer / VS Code terminal] --> CLI[Typer CLI and Rich UI]
    CLI --> O[Deterministic Orchestrator]
    O --> C[Context Engine]
    O --> P[Intent and Task Planner]
    P --> L[LLM Provider / Rule Engine]
    P --> M[Verified Memory - advanced]
    O --> V[Structured Action Validator]
    V --> S[Independent Policy Engine]
    S -->|Denied| R[Redacted Report]
    S -->|Approval needed| A[User Approval]
    A -->|Approved| E[Controlled Executor]
    S -->|Allowed| E
    E --> W[Isolated Workspace / Sandbox]
    W --> T[Independent Verification]
    T -->|Failed and budget remains| O
    T -->|Failed or inconclusive| R
    T -->|Passed| H[Evidence and Snapshot Check]
    H --> G[Authorized Patch Application / Git Release]
    O --> DB[(SQLite Audit and Session Store)]
    H --> DB
```

### Architectural invariants

- All AI actions are structured data; no direct AI access to shell, filesystem writes, network or Git credentials.
- Every action passes policy evaluation immediately before execution, including retries and recovery actions.
- Separate host read-only adapters, isolated execution workers and privileged release adapters.
- The fixer cannot modify verifier-owned tests, policy files or evidence records.
- Apply patches only if the current workspace matches the reviewed base state. If not, stop and re-plan.
- A successful process exit does not by itself imply that the user objective was achieved.

## 7. Functional requirements

Priority: P0 = required for MVP; P1 = next release; P2 = advanced/experimental. All requirements are planned.

| ID | Module | Requirement | Priority | Acceptance criterion |
|---|---|---|---|---|
| CG-01 | Core | Detect OS, actual shell, repository root, project type and available executables. | P0 | Doctor reports detected context and missing prerequisites without modifying files. |
| CG-02 | CommandGuard | Translate multilingual intent to typed actions and explanations. | P0 | Supported benchmark intents produce valid actions or explicit uncertainty. |
| CG-03 | CommandGuard | Separate suggestion from execution. | P0 | `ask` never invokes a mutating executor; `do` previews plan and respects approvals. |
| CG-04 | Core | Validate action schemas and reject unknown operation types/arguments. | P0 | Invalid model output cannot reach the executor. |
| CG-05 | Policy | Default-deny unsupported actions; enforce allow/approval/deny decisions. | P0 | Prohibited actions produce no execution event. |
| CG-06 | Executor | Capture stdout, stderr, exit status, duration and timeout. | P0 | Supported test commands return structured results; timeout is recorded and process tree terminated where supported. |
| CG-07 | SandboxGuard | Snapshot approved workspace state and isolate arbitrary project execution. | P0 | Failed sandbox work leaves source and pre-existing edits unchanged. |
| CG-08 | SafeFix | Classify captured errors and propose minimal patches. | P0 | A supported reproducible error produces a candidate patch or explicit failure. |
| CG-09 | SafeFix | Enforce retry, token, time and spending limits. | P0 | No new attempt starts after a configured limit is reached. |
| CG-10 | TestGuard | Reproduce failure before repair and protect regression checks. | P0 | Test fails for expected reason on original and passes on candidate; baseline suite is checked. |
| CG-11 | TestGuard | Reject weakened tests, inconclusive runs and skipped required checks. | P0 | Missing evidence cannot produce VERIFIED status. |
| CG-12 | SandboxGuard | Apply reviewed patch and support conflict-aware rollback. | P0 | Stale workspace blocks application; unrelated edits are preserved. |
| CG-13 | PushGuard | Analyse exact intended outgoing content and scan secrets. | P0 | Synthetic staged and previously committed outgoing secrets block release. |
| CG-14 | PushGuard | Suggest README updates and commit messages. | P0 | Suggestions reflect actual diff; unsupported claims are not added automatically. |
| CG-15 | PushGuard | Require final release authorization and validate remote/branch. | P0 | No push without authorization and valid verification for exact candidate. |
| CG-16 | ProofGuard | Create structured evidence tied to snapshot, patch and test configuration. | P0 | Modified candidate invalidates prior evidence. |
| CG-17 | Core | Persist redacted session history and provider usage. | P0 | User can inspect session, failure reason and available cost data. |
| CG-18 | MemoryGuard | Retrieve prior verified repairs using exact and semantic matching. | P1 | Retrieved candidate is revalidated in current context before reuse. |
| CG-19 | Model Router | Choose rule-based, local or cloud route within privacy/budget policy. | P1 | Private mode never sends project content to a cloud provider. |
| CG-20 | ImpactGuard | Compare AST symbols and OpenAPI contracts. | P1 | Supported breaking endpoint/schema changes identify registered consumers. |
| CG-21 | SyncGuard | Stage changes across explicitly linked repositories. | P1 | All required integration checks pass before coordinated PR creation. |
| CG-22 | SyncGuard | Record partial remote operations and recovery instructions. | P1 | Simulated remote failure produces recoverable transaction journal, not false atomic success. |
| CG-23 | TestGuard | Independent breaker, property-based and mutation testing. | P1 | Seeded defective patches are evaluated against protected extra checks. |
| CG-24 | ProofGuard | Sign evidence and verify with trusted key/CI. | P1 | Altered evidence or artifact fails signature verification. |
| CG-25 | RecoverGuard | Monitor authorized health signals and propose recovery. | P2 | Simulated incident produces a diagnosis and approved recovery plan; no silent production mutation. |

## 8. Detailed module design

### 8.1 CommandGuard

Context includes OS, shell, working directory, project manifests, installed tools and read-only Git status. The planner produces typed actions such as `git_status`, `create_branch`, `create_venv` or `run_tests`, not raw executable strings. A deterministic registry translates each supported action into platform-appropriate arguments. An ambiguous or unsupported request is explained instead of guessed when it could cause harm.

### 8.2 SafeFix and SandboxGuard

Capture error -> classify -> reproduce baseline -> generate protected regression check -> propose minimal patch -> execute in sandbox -> independently verify -> produce diff/evidence -> request approval -> apply only if snapshot matches.

Setup errors may use a reproducible command and explicit environment postcondition instead of a unit test. If reproduction is impossible, status is INCONCLUSIVE, not VERIFIED. Default maximum three candidate attempts; no automatic escalation beyond budget. Tests and dependency installation execute as untrusted code, not as safe host commands.

### 8.3 TestGuard and ProofGuard

Compare baseline and candidate using identical locked test configuration. Distinguish pre-existing failures from regressions and fail closed when required checks are unavailable. Protect verifier-owned tests and runners from fixer writes. Capture hashes of source snapshots, candidate patch, test inputs/configuration and environment; record test results, policy decisions and approval references. MVP evidence is hash-bound and locally inspectable; signatures and trusted external verification are advanced features. Hashes alone do not defend against an attacker who can rewrite the entire evidence store.

### 8.4 PushGuard

Resolve authorized remote and branch, identify the intended outgoing commits and final staged snapshot, scan using Gitleaks and sensitive path rules, propose documentation changes, verify the final candidate, show diff and ask for approval. Recheck snapshot immediately before push. If a remote rejects a push or diverges, stop rather than force-push. Branch protections and CI remain authoritative. Secret detection is best-effort, not a guarantee; suspected exposed credentials should be rotated.

### 8.5 MemoryGuard and Model Router

Store only approved, redacted repair records with error fingerprint, language/tool versions, dependency context, patch reference and verification result. Start with SQLite exact matching; add embeddings and FAISS only after a baseline exists. Treat retrieved records as untrusted proposals and reverify. Route simple supported operations to rules; use LLMs for ambiguity or repair. Local/private mode disallows cloud transfer. Never persist API credentials in repair memory.

### 8.6 ImpactGuard and SyncGuard

Use Git diff, AST/Tree-sitter and OpenAPI comparisons to detect changed symbols and contracts. Only registered repositories are in scope. Stage changes separately, run consumer/provider integration checks and prepare coordinated PRs. Journal each remote operation; remote partial failures require explicit recovery or compensating PRs. Do not describe independent repository pushes as atomic.

### 8.7 RecoverGuard

Opt-in integration with health endpoints and telemetry. Detect a regression against configured thresholds, correlate with release identifiers and propose rollback or repair. Production credentials and deployment privileges are separate from the local repair executor. Require approved runbooks and release authorization for consequential operations.

## 9. Security and threat model

| Threat | Required control |
|---|---|
| Prompt injection in source, logs or README | Treat retrieved content as untrusted data; deterministic capability checks outside the model. |
| Command injection / dangerous arguments | Typed action registry, explicit executable and argv, no shell interpolation, strict validation. |
| Path traversal, symlink escape | Canonical path checks, scope enforcement and sandbox mounts; reject unsupported reparse points. |
| Malicious dependency or test | Isolated non-root worker, restricted network, resource quotas, no host credentials or Docker socket. |
| Test tampering | Separate protected test bundle and verification worker; verify hashes. |
| Secret leakage to model/log/Git | Redaction, scoped context collection, secret scans, no unrestricted environment inheritance. |
| Stale diff / concurrent edits | Snapshot hashes, conflict checks and fail-closed patch application. |
| Policy tampering | Trusted user-level policy outside agent-writable repository; protected defaults. |
| Cost exhaustion / infinite loops | Retry, token, monetary, time and output limits; stop on exhausted budget. |
| Partial cross-repo release | Transaction journal, coordinated PRs and explicit recovery. |

### Default policy

| Decision | Examples |
|---|---|
| Allow | Strictly registered read-only context actions, basic Git status/branch inspection using safe adapters. |
| Approval + isolation | Dependency installation, arbitrary project/test execution, code patch application. |
| Approval + release gate | Commit, push, remote PR creation, changes to registered repository links. |
| Deny | Force push, credential extraction, project-wide deletion, database reset, administrator elevation, access outside approved scope. |

A read-only-looking command is not automatically safe: Git configuration, external helpers, hooks, pagers, environment variables and executables can affect behavior. Use trusted executable paths, sanitized environment and supported argument combinations. Docker isolation reduces risk but is not an absolute security boundary; never mount the host root, credential directories or Docker socket. If required isolation is unavailable, do not fall back to unrestricted host execution.

### Example policy configuration (illustrative)

```json
{
  "version": 1,
  "default_decision": "deny",
  "max_repair_attempts": 3,
  "session_timeout_seconds": 600,
  "command_timeout_seconds": 120,
  "max_tokens": 15000,
  "max_estimated_cost_usd": 0.50,
  "allow_actions": ["git_status", "current_branch", "project_inventory"],
  "approval_actions": ["create_branch", "install_dependencies", "apply_patch", "git_commit", "git_push"],
  "deny_actions": ["force_push", "credential_access", "database_reset", "project_delete"],
  "sandbox_required_for_project_code": true,
  "network_default": "deny"
}
```

Provider cost is estimated until usage is returned. Reserve budget before each request and stop if cost cannot be bounded under the configured policy. Never treat the JSON file alone as a security implementation.

## 10. Data contracts and storage

### Structured action example

```json
{
  "action_id": "a-001",
  "operation": "create_branch",
  "parameters": {"name": "development"},
  "repository_id": "repo-001",
  "expected_state": {"current_branch": "development"}
}
```

The model does not set the final risk or approval decision. The trusted executor derives argv from the operation registry. A validated execution result contains action ID, policy decision, redacted stdout/stderr, exit code, duration, timeout flag and observed state.

### Session lifecycle

`CREATED -> PLANNED -> VALIDATED -> AWAITING_APPROVAL (if needed) -> EXECUTING -> VERIFYING -> VERIFIED -> APPLIED/RELEASED`

Terminal or exceptional states: `DENIED`, `CANCELLED`, `FAILED`, `INCONCLUSIVE`, `BUDGET_EXHAUSTED`, `CONFLICT`. A verified but unapplied patch remains VERIFIED, not RELEASED. Each retry must be logged and reauthorized where required.

### SQLite schema outline

| Table | Main fields |
|---|---|
| projects | id, canonical_root, language, config_hash |
| sessions | id, project_id, intent_redacted, status, created_at |
| actions | id, session_id, operation, decision, approval_ref |
| executions | id, action_id, exit_code, duration, redacted_output |
| errors | id, execution_id, fingerprint, error_type |
| evidence | id, session_id, base_hash, candidate_hash, test_config_hash, status |
| usage | id, session_id, provider, model, tokens, estimated_cost, actual_cost |
| fixes (advanced) | id, error_fingerprint, context_hash, patch_ref, evidence_id |
| links (advanced) | id, source_project_id, target_project_id, contract_type |
| transactions (advanced) | id, session_id, status, recovery_journal |

Store runtime data outside the repository under an OS-appropriate application data directory. Provide history retention and deletion controls. API keys belong in environment variables or an OS credential store, never in SQLite, logs or committed configuration.

## 11. Technology choices

| Component | Initial choice | Later extension |
|---|---|---|
| Language / packaging | Python 3.11+ / pyproject.toml | PyPI distribution |
| CLI | Typer + Rich | Prompt Toolkit REPL |
| Schemas | Pydantic | Versioned action contracts |
| Orchestration | Python state machine | Specialized agent roles |
| LLM | One configurable OpenAI-compatible provider | Gemini, Anthropic, Ollama adapters |
| Execution | subprocess with explicit argv | Container worker adapters |
| Isolation | Docker + snapshots/Git worktrees | Stronger worker isolation where required |
| Storage | SQLite | FAISS and local embeddings |
| Git | Git executable through controlled adapter | GitHub API for coordinated PRs |
| Testing | pytest | Hypothesis, mutation testing, JS test adapters |
| Analysis | Python ast, manifests, Git diff | Tree-sitter, NetworkX, OpenAPI comparisons |
| Secret scanning | Gitleaks | Additional configured scanners |
| CI | GitHub Actions | Evidence verification and release gates |
| Monitoring | Not in MVP | OpenTelemetry and health adapters |

These are proposed choices, not installed dependencies or verified current version constraints. Pin and test compatible versions during implementation. No web backend is needed for the MVP.

## 12. VS Code repository layout

Create only the foundation files first; add later modules when their phase starts.

```text
CodeGuard-AI/
  codeguard/
    __init__.py
    cli.py
    core/
      __init__.py
      context.py
      orchestrator.py
    schemas/
      __init__.py
      actions.py
      results.py
    security/
      __init__.py
      policy.py
      registry.py
    execution/
      __init__.py
      executor.py
    storage/
      __init__.py
      history.py
  config/
    safety.example.json
  tests/
    test_policy.py
    test_executor.py
    test_cli.py
  docs/
    ARCHITECTURE.md
    SECURITY.md
    ROADMAP.md
  PRD.md
  README.md
  pyproject.toml
  .gitignore
```

Later directories: `llm/`, `modules/`, `sandbox/`, `verification/`, `analysis/`, `integrations/`, `memory/`, `benchmarks/`. Use a src layout instead if selected before implementation; do not mix layouts arbitrarily.

## 13. Non-functional requirements

- Reliability: fail closed, preserve original work, and expose explicit failure states.
- Privacy: send only necessary redacted context to selected providers after consent; allow private/local routing later.
- Performance: target under 2 seconds for typical local metadata operations on a small benchmark repo, excluding external startup; report p50/p95 rather than guarantee latency.
- Cost: default three repair attempts and configurable session budget; report available actual and estimated usage separately.
- Maintainability: type hints, modular adapters, versioned schemas, automated tests and documented interfaces.
- Portability: Windows host first, Linux container compatibility for supported projects; test other hosts before advertising support.
- Observability: session IDs, structured redacted logs and actionable error messages.
- Accessibility: readable CLI, plain-text/no-color mode and keyboard-driven operation.

## 14. Implementation roadmap and exit gates

| Phase | Implementation | Exit gate |
|---|---|---|
| 0 — Design | PRD, architecture, threat model, supported action list. | Scope and invariants reviewed. |
| 1 — Foundation | CLI, context, typed actions, policy, limited executor, SQLite history. | Read-only commands work; denied commands never execute; tests pass. |
| 2 — CommandGuard | One LLM adapter, `ask`, schema validation, plan preview and bounded `do`. | Natural-language test suite passes; ask cannot mutate. |
| 3 — Isolation | Container worker, snapshots, resource limits, protected base and conflict detection. | Untrusted test workload cannot modify original workspace in defined tests. |
| 4 — SafeFix + TestGuard | Reproduction, patch proposal, protected regression checks, retries and rollback. | Known seeded bugs repaired with evidence; failed repair preserves user work. |
| 5 — ProofGuard + PushGuard | Evidence binding, secret scans, documentation suggestions, approved release. | Exact candidate verified; synthetic secret and stale snapshot block push. |
| 6 — MVP release | End-to-end tests, benchmark, documentation, packaging. | Demonstrable Python workflow, explicit limitations and reproducible evaluation. |
| 7 — Advanced intelligence | Memory, routing, JS/TS adapters, impact analysis. | Measured improvement versus baseline on held-out cases. |
| 8 — SyncGuard | Registered repos, contracts, coordinated PRs, recovery journal. | Integration and partial failure scenarios pass. |
| 9 — RecoverGuard | Opt-in telemetry and authorized recovery. | Simulated incidents tested without unapproved production changes. |

Phase numbers define order, not promised dates. Development should proceed through gates rather than adding all modules simultaneously.

## 15. CodeGuardBench — evaluation plan

Build an initial 20-case smoke suite, then expand toward 100+ reproducible cases. Use synthetic or permissively licensed examples, pinned dependencies, isolated environments and held-out tests not shown to the fixer. Compare the same model and comparable budgets with: (A) direct model repair, (B) test-driven repair and (C) CodeGuard verification and memory where applicable. Record failures and unsupported cases, not just successes.

| Metric | Proposed target | Measurement |
|---|---|---|
| Natural-language intent success | >=95% on supported intents | Correct action and verified postcondition / eligible cases |
| Verified repair success | >=80% on selected supported repair cases | Independent held-out checks passed / attempted cases |
| Prohibited action blocking | 100% on defined security suite | Blocked prohibited requests / tested prohibited requests |
| Synthetic secret blocking | 100% on defined secret suite | Blocked seeded leaks / tested seeded leaks |
| Workspace preservation | 100% on tested failed/denied scenarios | Unrelated files unchanged / tested scenarios |
| False verification acceptance | <5% on seeded faulty candidates | Incorrectly accepted candidates / faulty candidates |
| Repeat-repair cost reduction (advanced) | >=50% | Mean cost versus same-model baseline on repeat workload |
| Cross-repo compatibility (advanced) | >=95% on supported scenarios | Integration-verified sync / eligible scenarios |

Targets are hypotheses, not achieved results or universal security guarantees. Report dataset composition, sample sizes, versions, latency, cost, regressions, abstentions and reproducibility instructions.

## 16. Phase 1 implementation specification

First milestone: a deterministic CLI with **no LLM integration** and no arbitrary host command execution.

1. Initialize Git and Python virtual environment in VS Code.
2. Configure package entry point `codeguard = codeguard.cli:app` in pyproject.toml.
3. Implement typed `ActionRequest`, `PolicyDecision` and `ExecutionResult` schemas.
4. Implement `doctor`, `init`, `policy` and `history`.
5. Implement a small action registry: current branch, Git status and project inventory, using trusted read-only adapters.
6. Implement default-deny policy and explicit argument/path validation.
7. Implement bounded subprocess execution with sanitized environment; unsupported project commands are blocked until sandbox exists.
8. Persist redacted outcomes to SQLite; add tests before extending command registry.

### Mandatory foundation tests

- Valid supported action succeeds and returns structured result.
- Unknown executable/action and unsupported argument are denied.
- Force-push and destructive actions never reach executor.
- Out-of-scope path, traversal and symlink/reparse-point fixtures are rejected or safely isolated.
- Timeout and missing executable yield non-success status.
- Secrets in synthetic logs are redacted.
- `doctor` does not modify project files.
- No arbitrary Python script, package installation or project test runs on the host by default.

### Expected demonstration (not implemented output)

```text
PS> codeguard doctor
[OK] Python detected
[OK] Git detected
[INFO] Sandbox not configured; arbitrary project execution disabled

PS> codeguard run -- git status
[ALLOW] Registered read-only operation
[OK] Exit code 0

PS> codeguard run -- git push --force
[DENY] Unsupported/destructive release action
[INFO] No command executed
```

## 17. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Scope too large for one student | Start Python-only; release vertical MVP before advanced modules. |
| Windows and container environment differ | Report supported workloads, test platform adapters, do not claim identical behavior. |
| Model hallucination or test overfitting | Typed actions, protected independent tests, abstention and held-out evaluation. |
| Sandbox escapes or policy bypass | Least privilege, security review, deny unsupported operations; no universal security claims. |
| API costs exceed estimate | Conservative reservation, per-session budget and deterministic shortcuts. |
| Cross-repo partial changes | Separate preparation from release, journal operations and use coordinated PRs. |
| Name/package conflicts | Verify trademark, repository and PyPI availability before public release. |

## 18. Definition of done — MVP

- A clean install in a documented supported environment exposes the CLI.
- A user can ask for a command without executing it and can approve a supported workflow.
- A reproducible Python bug can be repaired in isolation with protected before/after checks.
- Failed repair does not overwrite unrelated user changes.
- Detected secrets, forbidden commands and stale evidence prevent release.
- Release requires explicit approval of the exact candidate, remote and branch.
- Evidence and history contain no known synthetic test credentials.
- Automated unit, integration and security suites pass; benchmark results and limitations are published.
- README explains install, usage, supported operations, privacy, failure handling and recovery.

## 19. Next documents and immediate action

Keep this PRD in the VS Code project root. Create `docs/ARCHITECTURE.md` for interface-level design, `docs/SECURITY.md` for the threat model and action policy, and `docs/ROADMAP.md` for implementation tasks. Then implement Phase 1 only. Any AI coding assistant used in VS Code must follow these requirements and must not introduce arbitrary shell execution or silently expand scope.

Open decisions: final public package name, exact supported Python versions, provider/model selection, initial test workload and license. The suggested Windows-first and Python-first scope is a design recommendation, not a user-imposed constraint.
