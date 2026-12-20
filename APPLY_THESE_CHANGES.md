# CodeGuard AI · Version 2 — changed files only

This archive contains **only** files that are new or modified. Unzip it over
the root of your checkout (the folder containing `codeguard/`, `dashboard/` and
`tests/`); everything else is untouched. It supersedes the earlier V2 archive —
unzip it over that too.

```powershell
Expand-Archive CodeGuardAI-V2-changes.zip -DestinationPath . -Force
Remove-Item dashboard\src\TaskCenter.tsx -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -B -m benchmarks.retrieval
node --experimental-strip-types dashboard\connect.test.mjs
cd dashboard; npm run build; cd ..
.\.venv\Scripts\python.exe -B -m dashboard.server
```

## Connecting any GitHub repository

There was never an owner restriction. `dashboard/github_preview.py` accepts any
`https://github.com/{owner}/{repo}` that is **public** — the only checks are
that the URL is a GitHub repository, that it is not private, and that the
commit can be pinned.

What was wrong was where connecting lived. It existed only on the Repositories
tab, so the repository selector on a workflow offered your local workspace and
nothing else, which read as a forced choice. It now offers
**+ Connect a GitHub repository…** inline, with the URL field right there.

Links copied from anywhere in a repository are normalised to its root, so all
of these work:

```
https://github.com/expressjs/express
https://github.com/expressjs/express/tree/master/lib
https://github.com/expressjs/express/blob/master/lib/response.js
https://github.com/expressjs/express/issues/7560
https://github.com/expressjs/express.git
git@github.com:expressjs/express.git
github.com/expressjs/express
```

Look-alike hosts such as `github.com.evil.test` are rejected, as are private
repositories and non-GitHub URLs.

## Delete this file

| File | Why |
| --- | --- |
| `dashboard/src/TaskCenter.tsx` | Replaced by `dashboard/src/Workflow.tsx`. It embedded all six development interfaces on one page, which is the crowding the report flagged. Nothing imports it after this change. |

## New files (29)

**Durable agent memory**
```
codeguard/memory/__init__.py
codeguard/memory/store.py        SQLite: projects, sessions, runs, checkpoints,
                                 decisions, experiences, code index, settings
codeguard/memory/vectors.py      offline hashed-projection embedding + index
codeguard/memory/redaction.py    what memory is allowed to keep
```

**Repository intelligence**
```
codeguard/intelligence/__init__.py
codeguard/intelligence/symbols.py    symbol tables (Python ast; tree-sitter)
codeguard/intelligence/indexer.py    commit-pinned file/symbol/chunk index
codeguard/intelligence/hybrid.py     tiered retrieval and gap reporting
```

**Unified workflow**
```
codeguard/workflow/__init__.py
codeguard/workflow/lifecycle.py      states, stop table, timeline
codeguard/workflow/proof.py          evidence binding and the verdict
codeguard/workflow/orchestrator.py   the one orchestrator every task uses
```

**Dashboard**
```
dashboard/workspace_api.py       /api/v2 repositories, memory and runs
dashboard/src/Workflow.tsx       the one workflow page, used by all six tabs
dashboard/src/ConnectRepo.tsx    inline connector for any public repository
dashboard/src/connect.ts         the single connect flow (resolve, pin, import)
dashboard/src/Repositories.tsx   connect, switch, reindex, forget
dashboard/src/AgentMemory.tsx    inspect, limit and delete stored knowledge
dashboard/src/lifecycle.ts       shared lifecycle types and helpers
dashboard/src/workflow.css       V2 surfaces, in the existing dark identity
```

**Tests, benchmark and docs**
```
tests/test_memory_store.py           40 tests
tests/test_hybrid_retrieval.py       40 tests
tests/test_workflow_lifecycle.py     62 tests
tests/test_workspace_api.py          30 tests
tests/test_repository_urls.py        23 tests · any owner is accepted
tests/test_retrieval_benchmark.py    10 tests
dashboard/connect.test.mjs           URL normalisation (node)
benchmarks/retrieval.py              V1 vs V2 retrieval accuracy
docs/V2_ARCHITECTURE.md              what changed and why
```

## Modified files (8)

| File | Change |
| --- | --- |
| `codeguard/storage/history.py` | Extracted `prepare_private_db(...)` so the audit store and memory store share one implementation of the private-folder, ACL and symlink checks. `history.db` behaviour is unchanged. |
| `dashboard/task_agent.py` | `run_task` delegates to the shared orchestrator; `choose_sources` uses symbol-aware retrieval. Result keys, approval counts, consent text and every refusal message are preserved; `TaskError` now carries a structured stop. |
| `dashboard/server.py` | Mounts the V2 routes and adds them to the POST allowlist. The origin, host and bearer-token boundary is unchanged. |
| `dashboard/import_agent.py` | Records a durable session (metadata only) and indexes the commit; live session cap raised from 4 to 8. |
| `dashboard/src/main.tsx` | Sidebar grouped into Workspace / Development / Management, global repository and readiness header, routes for the new pages, Command Centre routes instead of embedding. |
| `dashboard/src/GithubPreview.tsx` | Uses the shared connect flow in `connect.ts` rather than its own copy. Same UI and behaviour. |
| `dashboard/src/WorkspaceHome.tsx` | No longer embeds the task interface; points at the page that owns each next step. |
| `README.md` | Version 2 section and a link to the architecture document. |

## Verification on your machine

```
pytest                       2115 passed, 27 skipped
connect.test.mjs             OK
benchmarks.retrieval         V2 matches V1 recall with 56% fewer sources
scripts.mvp_demo             OFFLINE_PASS (unchanged)
npm run build                clean (tsc --noEmit then vite build)
```

Nothing in the Safety Engine, TestGuard, ProofGuard, Safe Patch, policy,
permits or execution packages was modified.
