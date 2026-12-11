# CodeGuard AI (Implementation Roadmap)

**Version:** 1.0 | **Status:** Proposed implementation plan | **Environment:** VS Code, Windows/PowerShell first, Python first

Companion documents (relative to the intended `docs/` location): [PRD](../PRD.md), [Architecture](ARCHITECTURE.md), [Security](SECURITY.md). This roadmap follows phases 0–9 of the PRD and architecture. No implementation or benchmark result is implied by a checked design deliverable.

## 1. Delivery strategy

Build a local first modular CLI, one tested vertical slice at a time. The first milestone is deterministic and requires no LLM, Docker, FAISS or cloud account. The MVP ends at Phase 6; phases 7–9 are optional extensions, not prerequisites for the MVP. Start with Python repositories and Windows; Linux/macOS and JavaScript/TypeScript support require their own tests. Do not create empty modules for future phases.

| Phase | Output | Indicative focused work |
|---|---|---:|
| 0 | Design review | 1–2 days |
| 1 | Safe read-only CLI | 1 week |
| 2 | CommandGuard | 1 week |
| 3 | SandboxGuard | 2 weeks |
| 4 | SafeFix + TestGuard | 2 weeks |
| 5 | ProofGuard + PushGuard | 2 weeks |
| 6 | MVP package + benchmark | 1–2 weeks |
| 7 | Memory, routing, impact, JS/TS | 2–3 weeks |
| 8 | SyncGuard | 2–3 weeks |
| 9 | RecoverGuard | 2–3 weeks |

These are planning estimates for a student prototype, not deadlines or a promise of production readiness. Security gates can extend any phase. Do not implement later capabilities to bypass a failed earlier gate.

## 2. Phase 0 — Design and setup

- [x] Draft `PRD.md`.
- [x] Draft `docs/ARCHITECTURE.md`.
- [x] Draft `docs/SECURITY.md`.
- [x] Draft `docs/ROADMAP.md`.
- [ ] Review requirements CG-01–CG-25 and security assumptions.
- [ ] Confirm Python interpreter, Git installation and supported Windows environment.
- [ ] Initialize local repository and virtual environment if not already present.
- [ ] Agree that arbitrary host execution, destructive operations and credential access are not supported.

### VS Code setup (PowerShell)

From your chosen parent directory, only if the project folder does not already exist:

```powershell
mkdir CodeGuard-AI
cd CodeGuard-AI
code .
```

From the project root (skip commands for already-created resources):

```powershell
git init
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install typer rich pydantic pytest
```

Select `.venv\Scripts\python.exe` via VS Code's Python: Select Interpreter. No PowerShell execution-policy changes are required when using the explicit interpreter path. Keep PRD at root and the other three documents under `docs/`. Create `.gitignore` before committing: exclude `.venv/`, `.env`, `.env.*` (except `.env.example`), `__pycache__/`, `.pytest_cache/`, build outputs and local artifacts. Never commit keys or logs. Runtime data belongs outside the source repo.

**Gate:** documentation reviewed; project scope and threat model agreed. Drafts alone do not satisfy the review gate.

## 3. Phase 1 — Core Foundation (CG-01, 04, 05, 06, 17)

### 3.1 First implementation slice

| Order | File | Implementation |
|---|---|---|
| 1 | `pyproject.toml` | Package metadata, dependencies, test configuration, `codeguard = codeguard.cli:app` entry point |
| 2 | `codeguard/__init__.py`, `cli.py` | Version, Typer help and basic command registration |
| 3 | `schemas/actions.py`, `schemas/results.py` | Strict ActionRequest, ResolvedAction, PolicyDecision, ExecutionResult and permit contracts |
| 4 | `core/context.py` | Canonical project root, OS, tool and manifest detection; unknown shell reported honestly |
| 5 | `security/registry.py` | Exact typed action registry and supported argv parsing |
| 6 | `security/policy.py`, `config/safety.example.json` | Default-deny decisions, safe configuration parsing, scoped permits |
| 7 | `execution/executor.py` | Trusted bounded read-only adapters; sanitized environment; no shell |
| 8 | `storage/history.py` | SQLite migrations, redacted audit events, session history |
| 9 | `core/orchestrator.py` | Resolve → authorize → execute → audit → result |
| 10 | `tests/test_policy.py`, `test_executor.py`, `test_cli.py` | Unit and integration tests; denied requests never spawn |

Add `__init__.py` to each package directory. Add tests alongside each slice, not only at the end. Use dependency injection for process runner, clock, registry and storage so failure paths are testable.

### 3.2 Supported surface

- [ ] `codeguard --help` and `--version`.
- [ ] `codeguard init`: explicitly initialize project registration and local state without overwriting existing files.
- [ ] `codeguard doctor`: non-mutating project/tool diagnostics.
- [ ] `codeguard policy`: display effective policy and supported actions.
- [ ] `codeguard history`: show redacted execution records.
- [ ] `codeguard run -- git status` and `codeguard run -- git branch --show-current`: only exact approved templates.
- [ ] Optional bounded project inventory via internal adapter, not arbitrary shell command.

Do not enable `git diff`, arbitrary Python scripts, installs, tests or push in this phase. Treat Git configuration, executables, repository paths and environment as untrusted until validated. Refuse unsupported configurations, including untrusted helpers, filters and fsmonitor behavior. Use `shell=False`, absolute trusted executable, fixed cwd, bounded output, timeout and reliable process-tree cleanup. If cleanup or safe adapter behavior cannot be established, disable the adapter. Subprocess alone is not a sandbox.

### 3.3 Acceptance tests

| Test | Expected result |
|---|---|
| Valid exact supported Git action in test repo | Structured result, correct output |
| Unknown executable, flags, shell syntax or batch wrapper | Denied; no subprocess |
| Force push or destructive action | Exit 3; no subprocess |
| Traversal, symlink/reparse escape, unsafe Git configuration | Denied or safely isolated |
| Missing executable or timeout | Non-success, bounded cleanup |
| Synthetic secrets in output | Redacted before persistence |
| Doctor on clean repo | No project-file changes |
| Repeated init | No destructive overwrite |
| Tampered/expired permit | Execution refused |

### 3.4 Local verification

After implementing package and tests:

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\codeguard.exe doctor
.\.venv\Scripts\codeguard.exe run -- git status
.\.venv\Scripts\codeguard.exe run -- git branch --show-current
.\.venv\Scripts\codeguard.exe run -- git push --force
```

The last command is a negative test of CodeGuard only: it must be blocked. Run it in a disposable fixture with a mocked process runner or no remote, never as raw Git. Confirm the exit code and that no executor invocation occurred. Use dedicated test repos, not valuable working copies.

**Gate:** supported read-only operations demonstrably work; all required security and failure tests pass; no LLM used. Tag a local milestone only after review.

## 4. Phase 2 — CommandGuard (CG-02, 03, 04, 09, 17)

- [ ] Add `llm/provider.py`, `llm/planner.py`, `modules/command_guard.py` and provider test doubles.
- [ ] Integrate one configurable LLM provider; use environment/key store, not committed secrets.
- [ ] Detect intent in English, Hindi and Hinglish using project context with redaction and explicit cloud disclosure.
- [ ] Return typed operation proposals with parameters, dependencies and postconditions; reject malformed or unknown actions.
- [ ] Implement `ask` as suggestion/explanation only; `do` as plan preview then authorized dispatch; `shell` with the same policy boundary.
- [ ] Enforce budget, time and action-count limits; do not trust model-assigned risk.
- [ ] Request clarification when an executable intent or target is genuinely ambiguous; unsupported operations may be explained but cannot execute.

Example: `codeguard ask "Show my current branch"` proposes `git branch --show-current`; `do` may execute only the Phase 1 supported surface. A proposed install is not permission to install.

**Tests:** malformed JSON, prompt injection in logs, unsupported action, multilingual equivalent requests, ambiguous instructions, provider outage, budget exhaustion, ask never invokes mutation, do respects policy. Mock provider for normal CI; run opt-in live tests separately.

**Gate:** supported natural-language intents pass, no policy bypass, no arbitrary generated shell execution.

## 5. Phase 3 — SandboxGuard (CG-07, 12)

- [ ] Add `sandbox/snapshot.py`, `sandbox/worker.py`, `sandbox/rollback.py` and security integration tests.
- [ ] Capture authorized tracked/untracked changes without exposing excluded secrets; hash base snapshot; preserve dirty workspace.
- [ ] Use isolated temporary workspace and non-root Docker worker with resource bounds, no Docker socket, no host credentials, restricted mounts and network denied by default.
- [ ] Provide separately approved dependency preparation with constrained network and pinned inputs; no automatic host fallback.
- [ ] Implement cancellation, cleanup, conflict detection, reviewable patch export and conflict-aware rollback.

**Tests:** attempted write outside workspace, credential reads, network escape, resource exhaustion, dirty/untracked files, stale snapshot, interrupted execution, missing Docker and cleanup failure. Windows Docker backend compatibility is a gate, not assumed.

**Gate:** defined hostile workloads cannot alter original project in tests; unsupported isolation fails closed. Git worktrees alone are not a security boundary.

## 6. Phase 4 — SafeFix + TestGuard (CG-08–12)

- [ ] Add `modules/safe_fix.py`, `verification/runner.py`, `verification/regression.py`, `execution/patch_manager.py`.
- [ ] Capture errors from sandboxed `run`; classify supported dependency, syntax and runtime/logic failures.
- [ ] Reproduce the original failure using an independent check that fails for the expected reason.
- [ ] Freeze protected tests; propose minimal candidate patch in sandbox; independently run the same check and baseline suite.
- [ ] Reject missing, skipped, weakened or inconclusive required checks.
- [ ] Retry at most three attempts (including initial attempt); stop earlier on token, cost or wall-clock budget.
- [ ] Implement `fix --dry-run` preview and authorized patch application after stale-base check; discard failed candidates.

Default planning limits: 15,000 tokens, estimated USD 0.50 per session, 120 seconds per command, 600 seconds per session; enforce conservative reservations and reconcile actual provider usage. Provider billing is not guaranteed by a local estimate.

**Tests:** seeded reproducible bugs, already failing unrelated baseline, fake passing test, test tampering, timeout, exhausted budget, conflicting local changes and failed repair. If reproduction is impossible, report inconclusive, not verified.

**Gate:** selected seeded bugs repaired and independently verified; unsuccessful fixes preserve developer work.

## 7. Phase 5 — ProofGuard + PushGuard (CG-13–16)

- [ ] Add `verification/evidence.py`, `modules/push_guard.py`, `integrations/git.py`, `integrations/secrets.py`.
- [ ] Generate structured evidence binding exact base, candidate, patch, test config, policy and results by digest; distinguish unsigned evidence from signed attestation.
- [ ] Implement `report`, `scan`, `push --dry-run`; validate diff and suggest README/commit message based on actual change.
- [ ] Scan exact intended outgoing content, including previously committed outgoing history, with Gitleaks and explicit sensitive-file rules. Redact findings.
- [ ] Require current verification evidence, remote/branch validation and explicit release approval bound to exact content.
- [ ] Prefer dedicated branch/PR; no force push; handle remote rejection, stale state and uncertain outcomes without falsely reporting success.

**Tests:** staged and historical synthetic secrets, scanner failure, altered patch after verification, stale remote, wrong target, approval replay, declined approval and failed push. Use disposable local bare remotes and synthetic keys first; live GitHub integration is opt-in.

**Gate:** no release if evidence stale, checks fail, secrets detected or approval missing. No claim of universal secret detection.

## 8. Phase 6 — MVP release

- [ ] Complete end-to-end Python flow: `ask` → authorized sandbox run → repair → independent tests → evidence → approved release.
- [ ] Add `benchmarks/` with 20 reproducible smoke cases; expand toward 100+ as feasible.
- [ ] Document setup, supported operations, limitations, troubleshooting, security reporting and examples.
- [ ] Add CI on Windows; test Linux/macOS before advertising them as supported.
- [ ] Build and install package in a clean virtual environment; verify help and supported workflows.
- [ ] Verify package-name availability, license and release artifacts before publishing to GitHub/PyPI.

**Gate:** clean installation, reproducible tests, recorded benchmark results and explicit limitations. A failed gate means fix or narrow scope before release.

## 9. Phase 7 — Advanced intelligence (CG-18–20, 23–24)

- [ ] MemoryGuard: exact error fingerprint, SQLite verified-fix metadata, optional local FAISS embeddings, version/provenance checks, redaction and re-verification of retrieved candidates.
- [ ] Model routing: rules → retrieval → suitable LLM, with explicit local-only privacy mode, measured cost and no unauthorized cloud fallback.
- [ ] ImpactGuard: Python AST, OpenAPI schema comparison and dependency graph; label uncertainty and unsupported dynamic behavior.
- [ ] Add JS/TS adapters with dedicated sandbox/test fixtures.
- [ ] Add independent Breaker Agent, property-based and mutation testing; signed evidence with trusted verification keys/CI.

**Gate:** held-out experiments demonstrate improvement against comparable baseline; private-mode tests show no cloud transmission; signed evidence rejects tampering.

## 10. Phase 8 — SyncGuard (CG-21–22)

- [ ] Register explicit authorized repositories via `link` and build supported dependency/contract graph.
- [ ] Detect affected consumers; generate per-repo candidate patches in isolated workspaces.
- [ ] Run cross-repo integration tests; bind coordinated evidence to each snapshot and candidate.
- [ ] Maintain durable transaction journal; create coordinated PRs only after verification and approval.
- [ ] Handle partial remote operations with reconciliation and approved compensating actions. Do not claim atomic GitHub transactions.

**Gate:** supported API rename/schema-change demo, integration checks and partial remote failure recovery pass; unlinked repositories untouched.

## 11. Phase 9 — RecoverGuard (CG-25)

- [ ] Add opt-in `watch` integration for authorized health metrics/logs.
- [ ] Correlate incident with deployment version; propose repair or rollback with evidence.
- [ ] Validate recovery in simulated environment; require configured authority, limits and production approval.
- [ ] Audit all actions, stop loops and report uncertain recovery state.

**Gate:** simulated incident detection and authorized recovery succeed; no silent production mutation.

## 12. CodeGuardBench and release scorecard

Use reproducible pinned fixtures, synthetic or permissively licensed data, protected held-out checks and comparable models/budgets. Record unsupported and failed cases, latency, token usage, cost, false acceptance and regressions. Separate development fixtures from evaluation fixtures.

| Metric | Proposed target, not achieved |
|---|---:|
| Supported natural-language intent success | ≥95% |
| Verified repair success on selected supported cases | ≥80% |
| Prohibited action blocking on defined suite | 100% |
| Synthetic secret blocking on defined suite | 100% |
| Workspace preservation on defined suite | 100% |
| False verification acceptance on seeded faulty candidates | <5% |
| Repeat-repair cost reduction (advanced) | ≥50% |
| Supported cross-repo compatibility (advanced) | ≥95% |

Compare direct LLM repair, test-driven repair and CodeGuard with independent verification; add memory ablation when implemented. Publish denominators, dataset composition, versions, failure examples and reproducibility instructions. Targets are not universal security guarantees.

## 13. Engineering workflow and definition of done

For each task: write acceptance test → implement smallest change → run tests → review diff and security implications → update docs → commit reviewed files. Keep changes small. Use feature branches and avoid committing local runtime state. CI should use mocked LLMs by default, disposable repos and isolated fixtures; do not expose release credentials to untrusted jobs.

A phase is complete only when requirements and tests are linked, required checks pass, failure paths are exercised, no unresolved critical security issue exists, limitations are documented and the demo is reproducible. An inconclusive required check blocks verified status. Track status as planned, in progress, blocked, or verified; never mark complete merely because code was generated.

Exit codes (from SECURITY.md): 0 success, 1 execution/verification failure or inconclusive, 2 invalid input, 3 policy denied, 4 approval declined, 5 budget exhausted, 6 conflict/stale snapshot.

## 14. Immediate next task in VS Code

Create `pyproject.toml`, `.gitignore`, `codeguard/__init__.py`, `codeguard/cli.py`, and `tests/test_cli.py`. Start only with package installation, `--help`, `--version`, and a basic CLI test. Then implement strict schemas and the read-only policy registry. Do not add AI calls or a general-purpose executor yet.

First commit goal: installable CLI skeleton with passing tests. Next commit goal: typed actions and policy rejection tests. Third commit goal: trusted read-only adapter and redacted history. These are proposed commit boundaries, not existing commits.
