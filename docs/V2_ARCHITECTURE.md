# CodeGuard AI · Version 2 architecture

This is the integration refactor the V2 improvement report asked for. It adds
no new safety surface: the Safety Engine, TestGuard, ProofGuard, Safe Patch and
the existing repair modules are unchanged and are still the only things allowed
to resolve, authorise or execute anything. What changed is that the workflow
around them is now one implementation instead of several.

## What was wrong, and what answers it

| Reported flaw | V2 answer |
| --- | --- |
| Overcrowded interface; Agent Workspace and Command Centre overlap | Sidebar grouped into Workspace / Development / Management; one shared workflow page; the Command Centre routes to a workflow instead of embedding six |
| Fragmented repository state | One repository session, shown in a global header on every page, with durable session records |
| Unreliable source selection | Symbol-aware hybrid retrieval with exact definition lookup, test co-retrieval and reported gaps |
| Incomplete repair lifecycle | One lifecycle with runtime verification and evidence bound to the exact diff |
| Confusing safety and error feedback | A single stop table: every stop carries a reason **and** the action that clears it |
| Weak cross-task continuity | Durable SQLite memory: sessions, checkpoints, decisions, experiences and a code index |
| Limited real-world validation | A retrieval benchmark that scores the recorded failures and runs in CI |

## Modules

```
codeguard/memory/         durable agent memory
  store.py                SQLite: projects, sessions, runs, checkpoints,
                          decisions, experiences, code index, settings
  vectors.py              offline hashed-projection embedding + index
  redaction.py            what memory is allowed to keep

codeguard/intelligence/   repository intelligence
  symbols.py              symbol tables (Python ast; tree-sitter elsewhere)
  indexer.py              commit-pinned file, symbol and chunk index
  hybrid.py               tiered retrieval and gap reporting

codeguard/workflow/       the shared task workflow
  lifecycle.py            states, stop table, timeline
  proof.py                evidence binding and the verdict
  orchestrator.py         the one orchestrator every task type uses

dashboard/workspace_api.py   V2 endpoints for repositories, memory and runs
dashboard/src/Workflow.tsx   the one workflow page, used by all six tabs
```

## The lifecycle

```
IMPORTED → ANALYSING → PLANNING → EDITING → TESTING
                                              ↓
   VERIFIED · CANDIDATE · REPORTED · NO_PATCH · BLOCKED · FAILED
```

Progress states move forward only, and a terminal state is final. **Only
`VERIFIED` may be described as a proven repair**, and it is reachable only
through `codeguard/workflow/proof.py`.

Every stop in `lifecycle.STOPS` carries four things: the code, the terminal
state, a reason in plain language, and a remediation. The dashboard publishes
the whole table at `/api/v2/readiness`, so a blocked task always answers "what
do I do now" with the same words the backend used.

## Retrieval

The recorded failures were one failure repeated: the agent ranked text instead
of locating a definition. V2 retrieves in tiers.

1. **Named paths** — a file the request names outright.
2. **Exact definitions** — symbols named in the request, resolved against the
   commit's symbol table. A request token that matches a real symbol is
   promoted even when no naming convention would have suggested it (`Editor`),
   and call syntax wins over vocabulary filtering (`add()`).
3. **Tests** — the test files that reference those symbols, because a repair
   without its test is not reviewable.
4. **Lexical** — BM25 over redacted term bags.
5. **Semantic** — cosine over the offline chunk vectors.

Tiers 4 and 5 are fused with reciprocal rank fusion, weighted by what a chunk
*is* — a function outranks a block, and a file that defines nothing at all is
data rather than behaviour. Once a definition and its test are in hand the
ranked tier contributes at most one supporting source, and candidates far below
the best score are cut rather than used as padding.

When a named symbol has **no** definition in the index, that is reported as a
gap with a concrete expansion instead of an edit against the wrong file.

### Measured

`python -B -m benchmarks.retrieval` scores both selectors over the recorded
failures, scaled to realistic repository size:

```
V1  definition found 5/5 · test found 4/4 · noise 16/25 selected sources
V2  definition found 5/5 · test found 4/4 · noise  2/11 selected sources
```

Same recall, 56% fewer sources sent to the model, and noise down from 64% to
18%. `tests/test_retrieval_benchmark.py` fails the build if V2 ever regresses
below V1.

## Connecting a repository

Any **public** GitHub repository is accepted, whoever owns it. There is no
allow-list and no notion of "your" repositories: `dashboard/github_preview.py`
matches `https://github.com/{owner}/{repo}`, rejects anything non-public, pins
the commit and verifies the downloaded bytes against it.

Connecting is available inline from the repository selector on every workflow
page (`dashboard/src/ConnectRepo.tsx`), not only from the Repositories tab, so
choosing a repository never looks like a forced choice between the local
workspace and nothing. `dashboard/src/connect.ts` holds the single connect
flow — resolve, pin, import the full archive, and fall back to a verified
source-only snapshot when the archive cannot be expanded — shared by the inline
connector and the full repository browser.

Links copied from anywhere in a repository are normalised to its root, so a
`tree/`, `blob/`, `issues/` or `.git` URL, or an `ssh` remote, all work.
Look-alike hosts such as `github.com.evil.test` are rejected.

## Evidence binding

A candidate is identified by its commit, the exact bytes of its diff, and the
before/after hashes of every changed file. Runtime evidence is accepted only
when it carries that same identity; anything else is `EVIDENCE_MISMATCH`.

| Baseline | Candidate | Outcome |
| --- | --- | --- |
| FAIL | PASS | `VERIFIED` — the only proven combination |
| PASS | PASS | `CANDIDATE` — a regression check, not proof of the fix |
| any | FAIL | `FAILED` — never reported as a repair |
| any | no tests / no runtime / no dependencies | `CANDIDATE`, unproven |
| mismatched binding | — | `FAILED` with `EVIDENCE_MISMATCH` |

## Memory

`memory.db` sits beside `history.db` in the same private, user-only folder, and
is a separate database because the audit store validates its own schema byte
for byte.

**Isolation and freshness.** Knowledge is keyed by project, branch and pinned
commit. Before any edit, indexed content hashes are compared against the
current source; a changed file blocks the task with `STALE_SOURCE` rather than
letting an edit be built against stale context.

**Verified versus guessed.** `verified` can only be set for an outcome that is
both `verified` and backed by `runtime_tests` — enforced in the API *and* by a
SQL `CHECK`, so a future caller cannot promote a guess with a flag. Only
verified lessons are offered back to the model.

**What is retained.** File hashes, symbol names, line ranges and identifier
terms. Not file contents, credentials, or logs. Everything written passes
through `codeguard/memory/redaction.py` first, which drops credential-shaped
tokens and withholds whole lines rather than masking them.

**User control.** The Agent Memory tab inspects counts, lists verified
knowledge, sets retention, turns code and experience memory off, and deletes by
scope. Repository bytes are never cached to disk — reconnecting a past session
refetches and reverifies the pinned commit.

## Approval boundaries

Unchanged in number and placement, now explicit in the orchestrator rather than
spread across call sites:

* **Paid model use** — approved once per run, showing the exact payload.
* **Writing a candidate** — approved against the exact diff.
* **Auto Mode** — one approval covers the whole bounded run: retrieval,
  editing, isolated testing, one corrected proposal after a validation refusal
  and one after a failed suite. Test output sent back to the model is redacted
  first.

Original files are never modified, and publication still requires separate
explicit approval.

## Running it

```powershell
.\.venv\Scripts\python.exe -m pytest -q          # 2115 tests
node --experimental-strip-types dashboard\connect.test.mjs
.\.venv\Scripts\python.exe -B -m benchmarks.retrieval
cd dashboard; npm run build; cd ..
.\.venv\Scripts\python.exe -B -m dashboard.server
```

The dashboard prints a private link; everything stays on loopback behind the
existing origin, host and bearer-token boundary.
