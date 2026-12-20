# Analyze and repair a public GitHub repository

Open the dashboard using the loopback link printed by the trusted server.
Keep that link private. In **Agent Workspace**, enter a public GitHub URL
and choose **Connect & scan**. The default branch and commit are resolved,
the pinned archive is downloaded to a temporary directory, and supported
source files are parsed automatically. Changing the branch starts a new
scan. A failed archive import falls back to a bounded, commit-verified,
read-only source projection. Select a smaller folder if needed.

The imported copy is separate from the CodeGuard checkout. All other
dashboard commands still use the original local workspace. A repository
does not need to contain Python to receive static findings. Private
repositories, authentication, pushing and publication are absent.

## Technology capabilities

| Technology | Source analysis | Candidate / runtime verification |
|---|---|---|
| Python | Python AST, tuple assertions, identity comparisons, mutable defaults, exception handlers, zero divisors, syntax | Selected deterministic corrections and parser/rule recheck; existing TestGuard for eligible Python layout only |
| JavaScript / TypeScript | Tree-sitter JS/TS/TSX grammar, assignment conditions, impossible typeof values, NaN comparisons | Known typeof misspellings can be corrected and rechecked statically; no npm build, compiler type-check, or project tests |
| React / Next.js | Manifest detection, JSX/TSX analysis, explicit alt checks | Static analysis only outside JS/TS rules; no application build or render |
| Node.js | package.json and Express/Fastify detection, JS/TS rules | Same restricted JS/TS candidate checks |
| Java | Parser, string reference and assignment/zero checks | No compilation or execution |
| C / C++ | Parser, assignment and zero checks; headers use C++ grammar | No compilation or execution |
| HTML / CSS | Parsers, duplicate attributes/IDs, missing alt, invalid hex colors | Static only |
| SQL | Parser, potentially unfiltered UPDATE/DELETE | Static only; dialect differences can yield unresolved parse errors |

Coverage displays parsed files, parser errors, skipped files, unavailable
parsers and detected manifests/frameworks. Dependencies are **not installed
or resolved**. The rule catalog is intentionally bounded; it is not
general semantic bug detection, exhaustive linting, or a security audit.
Verified means the particular static property is demonstrated, not
necessarily a runtime failure. Suspected means context/intent is needed;
unresolved means the parser cannot interpret a file. Empty results never
mean bug-free. Reproduction guidance is not a recorded project test.

## Static candidate approval

Findings identify code location, severity, evidence, reproduction guidance
and, where supported, a proposed diff. Only a known deterministic rule may
offer **Review & approve candidate**; a parser/rule preflight must pass.
Protected and test files cannot receive candidates. Partial projections
are read-only. The browser sends a server-owned finding index, never a
path, file content or command. The exact approved diff and hashes are
presented through the existing single-use websocket consent flow.

On approval, the agent creates a **fresh copy** of the pinned original
archive and replaces only the approved bytes at the designated path.
It verifies that the baseline static rule reproduced, approved bytes
match, the candidate parses, and that targeted rule is absent at that
location. The receipt records the original commit, rule, file, SHA-256
values, checks, and **runtime NOT RUN**. The candidate directory and
verification.json are listed in session history. It does not run project
code, change the original import or publish anything. Each candidate is
independent, not a cumulative multi-file repair. Save desired candidate
files and the receipt before OS temporary-file cleanup.

The rules are static deterministic corrections, not arbitrary model
generated patches; use the existing supervised Python runtime workflow
only for compatible repositories requiring actual isolated project tests.
No approval is inferred from a successful scan. Existing Safety Engine,
TestGuard, ProofGuard, PushGuard, LangGraph/LangChain integrations are
unchanged. Static receipt is **not** a ProofGuard runtime proof.

## Existing supervised Python runtime pathway

For extra context, the existing optional one-function read-only AI advice
remains available under its collapsed section. Automatic static scan does
not need a function selection. Only bounded, privacy-filtered snippets are available. Inspect the
outgoing text first. Model output is untrusted advice. Never execute commands
from an answer. No patch, test result or proof is created by that action.

For test-backed repairs use only reviewed, trusted Python projects compatible
with the existing TestGuard and repair grammars. These require 2 to 33 small
Python files, plain supported functions, direct pytest assertions, no test
plugins, unsupported metadata or configuration. Only README.md and LICENSE
are accepted as extra files by the existing repair layout check. No packages
are installed from a repository. Do not remove guardrails to force a run.
A partial scan never enables execution. The import limit is 20 MB compressed
and expanded, with 3000 archive entries. The static scanner checks up to
600 files, 128 KiB per file and 8 MiB source bytes; it lists up to 250
findings. A read-only projection is limited by the GitHub listing (1000
entries), at most 200 files and 2 MiB. Hidden, generated, excluded or
oversized paths may not be covered. Snapshot and AST limits separately
apply to the runtime Python pipeline.

Review the listed sources before enabling Docker. Find failures performs
local diagnosis. Find & repair with AI runs discovery again, asks permission
for each paid request and each Docker candidate, and separately confirms
the final write. The existing agent decides whether a single function or
a linked Python pair is eligible. Unsupported failures stop. Real execution
needs the same independently approved TestGuard image and descriptor as
the CLI. No automatic trust enrollment or alternate host runner exists.
The AI guard shares the existing dashboard session budget and expiration.

Only a successful application with matching ProofGuard evidence and passing
post-checks displays an applied result. A post-check failure can prompt for
a rollback using the existing private backup. Preserve any pending journal
and inspect patch-recover from the affected local folder if interrupted.
Switch to original copy re-extracts the original archive in a fresh folder
after consent, keeps the repaired folder and changes this panel's target.
It does not overwrite user changes. Review and save needed files from
temporary folders before OS cleanup. The last four imported handles are
held in server memory for up to one hour of access. Reload, navigation or
server restart may require reimporting. Do not navigate during an approval.

Run `python -m pytest -q tests/test_multi_scan.py tests/test_import_agent.py` from the trusted checkout after installing dashboard requirements.
The tests use simulated GitHub archives, Docker observations and model
responses, explicit test-only consent, disposable folder writes and a
separate proof format. They do not establish live GitHub compatibility,
a verified production model repair, pinned Gitleaks or release readiness.
