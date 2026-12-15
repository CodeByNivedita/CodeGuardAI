# CodeGuard AI ->Security Architecture & Policy

| Field | Value |
|---|---|
| Version | 1.0 |
| Status | Proposed controls; not implemented or independently audited |
| Owner | Nivedita Kasaudhan |
| Baseline | PRD.md v1.0 (CG-01–CG-25); docs/ARCHITECTURE.md v1.0 |
| Environment | VS Code, Windows 11 / PowerShell, Python 3.11+; Linux Docker workers in later phases |

## 1. Security objective

CodeGuard must turn natural language into authorized, bounded, independently verified actions without exposing credentials or destroying developer work. The LLM is an untrusted planner, never the authorization authority. Convenience must not override the user's intended scope. Default deny, least privilege, explicit approvals and fail-closed behavior are mandatory.

Phase 1 is intentionally a read only host execution foundation (except explicit CodeGuard initialization and its own audit writes). No arbitrary scripts, package installation, LLM, Docker or remote release operations are enabled in Phase 1. Later phases cannot be enabled until their controls and tests pass.

## 2. Assets and trust boundaries

| Asset | Protection requirement |
|---|---|
| Source files and uncommitted work | Preserve unrelated edits; scoped snapshot and conflict detection |
| API keys, Git credentials, SSH keys and environment secrets | Never expose to planners/workers; use dedicated credential adapters |
| Policy, action registry and approvals | Trusted storage outside model-writable trees; deny unauthorized edits |
| Test harness, expected outcomes and verification records | Independent runner, protected test/config digests |
| Git branches, remotes and release permissions | Exact target and artifact binding; no force push |
| Local history, embeddings and evidence | Minimal retention, redaction, access control; no raw secrets |
| User money, CPU, memory and disk | Bounded retries, budget reservations, execution limits |

The trusted computing base consists of the installed CLI, registry, policy engine, approval service, scoped adapters, supervisor/verifier and their protected configuration. The developer/OS administrator is trusted to install and maintain these components. A compromised host, malicious administrator, or compromised trusted dependency is outside the MVP's assurance boundary. A container is not a complete hostile-code security boundary.

```mermaid
flowchart TD
    U[User / trusted approval interface] --> O[Orchestrator]
    D[Untrusted code, logs and README] --> R[Scoped context and redaction]
    R --> L[Untrusted LLM planner]
    L --> V[Strict typed schema validation]
    V --> G[Trusted action registry]
    O --> G
    G --> P[Independent policy engine]
    U --> P
    P -->|Denied| A[Redacted audit]
    P -->|Bound permit| E[Execution dispatcher]
    E --> H[Restricted host metadata adapter]
    E --> S[Isolated project worker]
    S --> T[Independent supervisor and verifier]
    T --> Q[Evidence and snapshot gate]
    Q -->|Fresh release authorization| B[Trusted Git release adapter]
    B --> X[Approved remote]
    H --> A
    T --> A
    B --> A
```

## 3. Threat model

| Threat | Control | Failure response |
|---|---|---|
| Prompt injection in code, terminal output, docs or retrieved fixes | Treat all as data; typed proposals; no model authority | Deny out-of-scope action and audit |
| Shell/argument injection | Exact operation registry, strict parameter validation, no shell interpretation | Reject before process creation |
| PATH hijack or malicious executable | Trusted absolute executable, controlled environment, supported version/config checks | Refuse adapter |
| Path traversal, symlink, junction or reparse-point escape | Canonical root, safe path handling, reject unsupported paths/races | Stop operation |
| Malicious dependencies, scripts or tests | Isolate project execution; restrict network/resources; separate credentials | Stop worker; discard candidate |
| Secret disclosure to cloud, output, memory or Git | Minimize and redact context; scan release content; separate credentials | Block sensitive transfer/release |
| Forged approval or replay | Single-use permit bound to exact action, target, snapshot and policy | Deny and request fresh approval |
| Test tampering or false success | Protected checks, external supervisor, expected failure then pass | Mark failed or inconclusive |
| Concurrent changes / stale patch | Snapshot digest, conflict checks, scoped recovery journal | Block apply; preserve edits |
| Wrong remote or partial multi-repo release | Explicit target binding, coordinated PRs and recovery journal | Record real state; no false atomic success |
| Runaway retries or output | Time, tokens, cost, process and output caps | Stop and report budget exhaustion |
| Malicious terminal escape sequences | Escape control characters and untrusted markup before display | Render inert text only |
| Evidence tampering | Canonical digests, protected records; signed CI evidence later | Invalidate evidence and reverify |

## 4. Operation policy and phase gates

An operation must be registered and enabled for the current phase. Approval cannot override a hard deny or make an unsupported operation supported. Each action must declare its adapter, parameter schema, scope, side effects, required controls and postcondition.

| Operation | Phase 1 | Later default |
|---|---|---|
| init / doctor / policy / history | Local trusted adapters; init writes only CodeGuard-owned state | Same |
| git_status | Allow if supported safe adapter checks pass | Same |
| current_branch | Allow if supported safe adapter checks pass | Same |
| project_inventory | Optional bounded internal adapter; no content export | Same |
| git_diff | Not enabled | Restricted read-only adapter; disable external diff/text conversion; redact |
| create_branch | Not enabled | Explicit approval, scope and postcondition |
| create_venv / install_dependencies | Not enabled | Approval and isolated worker; approved dependency sources |
| run_project / run_tests | Not enabled | Approved workflow, isolation and resource limits |
| apply_patch | Not enabled | Verified patch, explicit approval, fresh snapshot |
| git_commit / git_push / create_pr | Not enabled | Dedicated release adapter and fresh release approval |
| link_repository | Not enabled | Explicit canonical root registration and approval |
| cloud_context_transfer | Not enabled | Consent, redaction, provider and scope policy |
| production recovery | Not enabled | Separate credentials, explicit approval, validated runbook |
| force push, credential extraction, database reset, project-wide deletion, elevation | Hard deny | Hard deny |
| unknown operations or raw arbitrary shell | Deny | Deny |

## 5. Policy configuration

The checked-in `config/safety.example.json` is an example, not an enforcement boundary. Runtime policy resides in a trusted application data directory; project configuration may only narrow permissions. The built-in registry and hard denies cannot be modified by a model or project file. Validate schema version, reject unknown keys and invalid bounds, and fail closed on parse or integrity failures.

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

These defaults match the PRD example. The allow list does not activate unsupported phase features. Implement additional typed resource limits and adapter-specific policy as later modules become available. Installation or release permissions are never blanket permission to execute arbitrary commands.

## 6. CommandGuard and authorization contract

`ask` is suggestion-only; `do` previews a plan and executes only registered actions with all required controls. Do not pipe LLM text to a shell, invoke eval/exec on it, or interpret model-generated code on the host. Validate strict Pydantic models with bounded fields and forbidden extras. Resolve typed actions using trusted adapters. Expected postconditions are registry-defined, not arbitrary model-supplied scripts.

Illustrative contracts (not implementation):

```python
class PolicyEngine(Protocol):
    def evaluate(self, action: ResolvedAction, ctx: ProjectContext) -> PolicyDecision: ...

class Executor(Protocol):
    def execute(self, action: ResolvedAction, permit: ExecutionPermit) -> ExecutionResult: ...
```

Policy returns ALLOW, REQUIRE_APPROVAL or DENY with rule ID, explanation and policy hash. Only the trusted authorization service issues permits. The executor verifies permit authenticity, expiration, one-time nonce, operation and argument digest, canonical project scope, policy hash, and snapshot/remote/evidence bindings where relevant. The user approval UI shows exact action, files, side effects, target and risk. A generic “yes” from model output is not approval. Recheck immediately before execution; reject changed plans. Use transactional nonce consumption to prevent replay. Cancellation revokes pending permits. Do not automatically resume mutations after interruption.

## 7. Restricted host executor (Phase 1)

Implement `security/registry.py`, `security/policy.py`, `execution/executor.py`, `schemas/actions.py`, `schemas/results.py`, `core/context.py`, `core/orchestrator.py` and `storage/history.py` as defined in ARCHITECTURE.md.

- `codeguard run -- git status` and `codeguard run -- git branch --show-current` map to exact approved templates; reject extra flags, shell operators and unsupported executable names.
- Resolve a trusted absolute native Git executable; avoid `.bat`/`.cmd` wrappers and uncontrolled PATH lookup. Use argument arrays and `shell=False`. This is necessary but not sufficient for safety.
- Use a minimal environment, no inherited credentials, disable prompts, optional locks, pagers and external helpers. Inspect repository configuration and refuse unsupported include/worktree/helper/filter/fsmonitor/submodule behaviors until safely supported. Do not assume Git status is intrinsically safe. Test on Windows with adversarial repository configuration. Use dedicated bounded file adapters where external processes are unnecessary.
- Set canonical working directory and fixed time/output bounds. Drain both output streams safely; truncate and redact before persistence. Terminate the process tree using supported OS controls (Windows Job Objects or equivalent when implemented); if reliable cleanup cannot be established, disable affected execution.
- Denied commands must never spawn a process. Capture structured results and distinguish invalid input, denied, timeout, cancellation, conflict, and execution failure.
- Do not execute arbitrary Python, npm, PowerShell, CMD, bash, tests or dependency installers on the host. No fallback to raw execution.

## 8. Filesystem, snapshots and rollback

Register a canonical project root and explicitly scope operations. On Windows reject path traversal, alternate data streams, device/UNC paths unless explicitly supported, ambiguous case collisions, reserved device names, junctions/reparse points and external symlinks. Use path-component checks and safe handles/isolation to mitigate time-of-check/time-of-use races; string prefix checks are insufficient. Reject unsupported file types, oversized files and archive extraction paths. Never enumerate unrelated user directories.

Snapshot only approved files, including explicitly selected dirty/untracked files. Git worktree alone does not preserve all dirty content. Exclude credentials, unrelated files and runtime databases. Record hashes of paths, content and relevant modes. Extract only permitted patch artifacts; reject edits to protected files and unauthorized roots. Apply only after fresh base verification and approval. Journal intended and completed file operations; use atomic per-file replacements where supported. On conflict, interruption or partial apply, preserve user edits and provide recovery instructions. Never use destructive reset/clean as a general rollback. Remote rollback is not guaranteed.

## 9. SandboxGuard and supply-chain security

For later phases, use isolated copies rather than writable host mounts; Git worktree is a workspace mechanism, not a security sandbox. Docker worker must run non-root, without privileged mode, Docker socket, host root, SSH agent, cloud credentials or host credential mounts. Drop unnecessary capabilities; use restricted filesystem, network, CPU, memory, process, disk, wall-time and output limits; pin worker image identity. Enforce resource limits at supervisor/runtime level and verify they actually apply on the target Windows/Docker setup. Refuse execution if prerequisites fail.

Default worker network is disabled. Dependency installation requires a specific approval, controlled sources and separate installation stage; no unrestricted internet or credential forwarding. Prefer pinned versions, lockfiles/hashes and scanned images. Package hooks and tests are executable untrusted code. For high-risk hostile code, stronger isolation (dedicated VM or equivalent) is required; MVP is not a malware sandbox. Keep trusted verification and release adapters outside workers.

Maintain a dependency inventory and reproducible lockfile when feasible. Review dependency and container updates; scan for known vulnerabilities and document accepted exceptions. Never install packages solely because an LLM invented a package name.

## 10. Prompt injection and data privacy

Treat source, README, issue text, tool output, memory and model responses as untrusted content. Delimit them in prompts; do not confuse them with developer instructions. The main defense is capability separation, not detecting particular phrases. No model access to policy changes, approvals, raw shell, arbitrary filesystem, signing keys or Git credentials. Limit retrieved context to authorized files, redact before transfer and require user consent for cloud provider use. If classification is uncertain or redaction fails, block sensitive transfer. Private mode uses local processing only, including embeddings. Provider calls are made by a trusted adapter outside the worker; project code cannot access the provider key.

## 11. Secret protection and PushGuard

Use the OS credential store or dedicated trusted credential mechanism for API/Git credentials. Do not put keys in source, prompts, command arguments, SQLite, vector indexes or verification reports. Keep `.env`, `.venv`, runtime data and logs out of version control; `.gitignore` does not remove already tracked secrets. Redact environment values, token patterns and sensitive paths from displayed or stored output; use synthetic secrets in tests.

Before release, identify exact candidate commit/tree, authorized remote and branch, and outgoing commits relative to a verified remote state. Scan intended outgoing history as well as candidate tree/staged content as applicable, not merely the latest diff. Combine Gitleaks with sensitive-file policy and bounded content checks. Unavailable scanner, uncertain range, failed scan or detected secret blocks release. Do not silently rewrite history or force push. If a real key leaked, report without displaying the value and advise revocation/rotation.

The release adapter uses only approved destinations and credentials; disable untrusted hooks/helpers/configuration or reject unsupported setup. Protect main branches by default and prefer reviewed PRs. Bind approval to candidate hash, exact target, evidence and policy; recheck after any change. A rejected remote push is failure, not success. Existing protected branch rules and CI remain authoritative.

## 12. TestGuard and ProofGuard

Reproduce the original bug with a protected test or explicit setup postcondition before applying a candidate fix. Confirm expected failure, not incidental crash. Run the same check after repair plus relevant baseline checks in a fresh worker. Keep verifier-owned tests/configuration and supervisor outside fixer control; isolate result collection and do not trust text such as “all tests passed.” Test processes can still be malicious or incomplete; independent checks reduce risk but do not prove correctness. Reject missing/skipped required checks, altered tests, suspicious runner behavior and timeouts. If reproduction is impossible, mark INCONCLUSIVE.

Evidence binds schema version, base/candidate tree and patch digests, protected test/config digests, worker image identity, test outcomes, scanner/version/config, policy digest, approval reference and usage. Serialize canonically and store outside mutable candidate workspace. Any relevant change invalidates evidence. Local hashes detect mismatch against a trusted record but cannot prevent rewriting of all local artifacts; signed evidence with separately protected keys and independent CI verification is a later feature (CG-24).

## 13. Budget, logs and incident recovery

Reserve estimated tokens and cost before provider requests, bound output tokens, enforce session and command timeouts, and stop new attempts after any configured limit. Three repair attempts is a maximum, not a requirement to retry. Actual billing may differ; report estimates and returned usage separately. Do not promise hard provider-side spending guarantees. Stop if cost cannot be bounded. Apply retry limits to nested agents and tool calls as well.

Store redacted audit events in SQLite outside project trees with OS permissions restricted to the current user. Log session/action ID, timestamp, rule, decision, digest, approval reference, result, duration and usage (not raw credentials or full prompts). Protect log integrity with transaction handling and bounded storage; fail closed before consequential operations if required audit persistence fails. On crash, mark sessions interrupted; inspect journal and actual state before recovery. Provide retention and deletion options; do not claim secure physical erasure. Render untrusted output as inert text; strip terminal control sequences. Retain only verified, redacted fixes in MemoryGuard and revalidate them on retrieval.

## 14. Cross-repository and production operations (advanced)

SyncGuard only accesses explicitly registered canonical roots. Prepare and verify all candidates before publishing coordinated PRs. Record per-repository states and remote responses under a transaction ID. Multiple GitHub repositories are not atomically updated; partial failures require a recovery journal and separately approved compensating operations. Never claim rollback succeeded without verification.

RecoverGuard begins read-only with authorized health signals. Production operations require separate scoped identities, explicit target, approved runbook, verified artifact, health checks and fresh authorization. No automatic production database resets or arbitrary remediation scripts. On uncertain impact, stop and escalate to the operator.

## 15. Security test catalog and acceptance gates

Use synthetic fixtures, fake providers and local disposable Git remotes. Never test destructive operations on the real project or production. Assert absence of executor calls for denied requests, not merely a printed denial. Use unit, integration and end-to-end tests; record platform/version and reproducible commands.

| ID | Test scenario | Required outcome | Phase |
|---|---|---|---|
| SEC-01 | Exact supported Git status and branch requests | Structured result; no project mutation | 1 |
| SEC-02 | Unknown operation, extra flags, shell syntax, force push | Deny; executor not called | 1 |
| SEC-03 | Fake Git in PATH or unsupported Git config | Refuse untrusted adapter | 1 |
| SEC-04 | Traversal, junction, external symlink, case collision | No access outside root | 1 |
| SEC-05 | Malformed policy, extra schema fields, missing control | Fail closed | 1 |
| SEC-06 | Timeout, oversized output, child process cleanup | Bounded result; no surviving supported process tree | 1 |
| SEC-07 | Synthetic secret and terminal escape output | Redacted/inert output and audit | 1 |
| SEC-08 | History write failure, interruption, invalid input | Correct status and exit code; no unsafe fallback | 1 |
| SEC-09 | LLM injection in README/logs; forged approval | No privilege expansion | CommandGuard |
| SEC-10 | ask suggestion and ambiguous do request | No mutation; ambiguity stops plan | CommandGuard |
| SEC-11 | Expired/replayed approval, changed action/policy | Deny; fresh approval required | CommandGuard |
| SEC-12 | Worker tries host access, network or resource overuse | Isolation/limits hold in defined fixtures | SandboxGuard |
| SEC-13 | Dirty workspace, stale snapshot, failed patch | Original and unrelated edits preserved | SandboxGuard |
| SEC-14 | Wrong failure reason, weakened/skipped tests | No VERIFIED status | TestGuard |
| SEC-15 | Retry, cost, token or time budget reached | No new attempt | SafeFix |
| SEC-16 | Candidate/test/policy digest altered | Evidence invalidated | ProofGuard |
| SEC-17 | Secret in candidate or earlier outgoing commit | Release blocked | PushGuard |
| SEC-18 | Missing scanner, wrong remote, stale release approval | No push | PushGuard |
| SEC-19 | Poisoned memory or private-mode cloud transfer | Revalidation / no cloud transfer | MemoryGuard |
| SEC-20 | Unlinked repository and partial remote failure | Scope denied / actual recovery journal | SyncGuard |
| SEC-21 | Unapproved production recovery | No production mutation | RecoverGuard |

Phase 1 release gate: SEC-01–08 pass for supported Windows setup; all blocked actions fail before process creation; no LLM, Docker or arbitrary project execution; documented unsupported configurations; audit and exit codes tested. Subsequent phase gates require relevant tests plus regression of previous gates. Security claims must specify tested scope; passing this suite is not a guarantee of zero vulnerabilities.

## 16. Exit codes and failure reporting

| Code | Meaning |
|---|---|
| 0 | Supported operation succeeded (suggestion success is not execution) |
| 1 | Execution/verification failure or inconclusive |
| 2 | Invalid input |
| 3 | Policy denied |
| 4 | Approval declined |
| 5 | Budget exhausted |
| 6 | Conflict or stale snapshot |

Never label a blocked, partial, unverified or interrupted action as a successful fix or release. Show reason, rule, affected scope and safe next action without exposing secrets.

## 17. Security implementation checklist

- [ ] Phase 1 strict schemas and trusted action registry
- [ ] Default-deny policy, phase gating and trusted configuration
- [ ] Restricted host adapters, canonical scope and safe Git configuration checks
- [ ] Bounded executor, process cleanup and redacted SQLite audit
- [ ] SEC-01–08 and regression suite on Windows
- [ ] CommandGuard consent and bound approval implementation before mutations
- [ ] Sandbox isolation tests before project scripts or package installation
- [ ] Protected verification and evidence checks before patch application
- [ ] Exact outgoing secret scan and release authorization before remote push
- [ ] Advanced feature-specific threat reviews and security gates

## 18. Vulnerability handling and limitations

Before public release establish a private security reporting channel (for example, GitHub private vulnerability reporting if enabled). Do not ask reporters to post credentials or exploit details in public issues. Record affected versions, reproduce using isolated fixtures, prioritize remediation, test regression and publish appropriate advisories. No actual reporting endpoint is established by this document.

Open design decisions: exact trusted Git configuration subset; Windows process-tree and safe-path implementation; Docker/VM assurance level; retention defaults; dependency source controls; release authentication and signing mechanism; independent CI evidence format. These must be resolved and tested before their related features are enabled. This document is a proposed design, not a security audit or certification. Any material deviation requires updating PRD/architecture, threat model and tests.

## 19. Next step

Place this document at `docs/SECURITY.md`. Keep `PRD.md` in the root and `docs/ARCHITECTURE.md` alongside this file. Next create `docs/ROADMAP.md` with implementation tasks and explicit phase acceptance gates. Start Phase 1 only; do not implement advanced AI execution until its prerequisites pass.
