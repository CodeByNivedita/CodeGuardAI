# CodeGuard AI · Version 2 — changed files only

Unzip over the root of your checkout (the folder with `codeguard/`, `dashboard/`
and `tests/`). It replaces the earlier V2 archive — unzip over that too.

```powershell
Expand-Archive CodeGuardAI-V2-changes.zip -DestinationPath . -Force
Remove-Item dashboard\src\TaskCenter.tsx -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -m pytest -q
cd dashboard; npm run build; cd ..
.\.venv\Scripts\python.exe -B -m dashboard.server
```

## Capacity — what size of repository is handled

| Budget | Was | Now |
| --- | --- | --- |
| Scanner files | 600 | **2,000** |
| Scanner source bytes | 8 MB | **24 MB** |
| Per file | 128 KB | **256 KB** |
| Source snapshot files | 200 | **900** |
| Source snapshot total | 2 MB | **12 MB** |
| Archive download / expanded | 20 MB | **60 MB** |
| Repository listing | 1,000 entries | **5,000** |
| Path depth | 4 segments | **8** |

Measured on this machine after the change:

```
 600 files ·  3.9 MB   scanned whole · first index  5.6 s · retrieval 1.0 s
1800 files · 11.7 MB   scanned whole · first index 17.3 s · retrieval 3.1 s
2600 files             truncated at 2,000 — and now says so
```

The source-snapshot path was the binding limit: **200 files / 2 MB** could not
hold a mid-sized library like pendulum, which is why connecting it failed.

## Fix Bug now actually produces a patch

Three regressions I introduced in the first V2 archive are fixed here:

* **Source was sent to the model without line numbers.** The provider prompt
  instructs the model to answer with *displayed inclusive line numbers*, and V1
  prefixed every shared line with its real number. V2 dropped that, so every
  numbered edit was a guess and failed anchor validation. The provider copy is
  numbered again; the copy used for validation stays raw, because it is compared
  byte for byte against the real file.
* **The request skipped the local privacy gate.** V1 ran `privacy_text()` over
  the prompt and issue; V2 sent them raw. Restored.
* **The whole issue object was sent** — number, state and an untruncated body.
  Now only a redacted title and a 1,600-character body, as before.

Also: the request is trimmed to fit the provider's 9,000-byte limit (with the
weakest sources dropped first and a note saying so) instead of failing as
`invalid_response`, and an unexpected failure now names its exception type
instead of the blanket "Task interrupted".

## The three real bugs behind what you saw

**1. "OS code 28" told you nothing.** That is `ENOSPC` — the drive holding your
Windows `TEMP` folder ran out of space while writing the snapshot. The message
now names the cause and the fix, and does the same for permission denied, path
too long, and too many open files. If it is still disk space, free space on the
TEMP drive; raising limits will not help that one.

**2. A truncated scan looked identical to a complete one.** Files dropped at a
budget were only counted, never explained, and `partial` meant something else
("source-only snapshot"), so it stayed `false`. Scans now return `truncated`
and `limit_hit` — *"602 file(s) were not scanned: this scan reads at most 2000
files. Select a folder inside the repository to focus it."* — shown on the
workflow page. The source snapshot reports its own limits the same way.

**3. Raising the limits would have made every task slow.** A 1,800-file
repository takes ~17 s to parse, and that ran on *every* task. There is now a
per-process index cache keyed by the snapshot digest: first task 17 s,
subsequent tasks ~0.01 s, and any file change produces a new key.

Because sessions hold their snapshot in memory and archives can now be 60 MB,
eviction is bounded by **total bytes (180 MB) as well as count (6)**, not count
alone.

## If a repository is still too big

Use the folder selector on the Repositories page to connect a subdirectory.
That is the intended answer for very large monorepos — the budgets exist to
bound memory and scan time, not as an arbitrary cap.

## Delete this file

| File | Why |
| --- | --- |
| `dashboard/src/TaskCenter.tsx` | Replaced by `dashboard/src/Workflow.tsx`. Nothing imports it. |

## Modified in this update (9 of 15)

| File | Change |
| --- | --- |
| `codeguard/security/source_reader.py` | Source-snapshot budget 200/2 MB → 900/12 MB, per file 128 KB → 256 KB. |
| `codeguard/security/inventory.py` | Path depth 4 → 8, entries 2,000 → 6,000. |
| `dashboard/multi_scan.py` | Scan budget 600/8 MB → 2,000/24 MB; reports `truncated`, `limit_hit`, `findings_truncated`. Also the PARSE001 duplicate fix. |
| `dashboard/github_import.py` | Archive limit 20 MB → 60 MB; OS errors explained in words instead of a bare code. |
| `dashboard/github_preview.py` | Listing 1,000 → 5,000 entries. |
| `dashboard/python_view.py` | Counts why each file was dropped and returns a one-line reason. |
| `dashboard/import_agent.py` | Session eviction bounded by bytes as well as count. |
| `codeguard/intelligence/indexer.py` | `index_sources_cached` — parse once per snapshot. |
| `tests/test_retrieval.py` | Used a hardcoded 128 KB; now reads the constant so it tracks the limit. |

Earlier V2 changes (unified lifecycle, symbol-aware retrieval, durable memory,
inline repository connect, the regrouped dashboard) are all still included —
see `docs/V2_ARCHITECTURE.md`.

## Verification

```
pytest                 2149 passed, 27 skipped
connect.test.mjs       OK
benchmarks.retrieval   V2 matches V1 recall with 56% fewer sources
scripts.mvp_demo       OFFLINE_PASS
npm run build          clean
```

Nothing in the Safety Engine, TestGuard, ProofGuard, Safe Patch, policy,
permits or execution packages was modified.
