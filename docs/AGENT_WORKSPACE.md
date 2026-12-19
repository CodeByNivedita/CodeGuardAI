# Agent workspace

Use the trusted local dashboard setup in DASHBOARD.md. Build from the checkout
with npm --prefix dashboard run build. Restart the local server after a build.
Keep the private launch URL and tab token to yourself. Open Agent workspace
from the sidebar or Overview. The Command center link keeps existing reviews
and approval dialogs intact. Unified repair remains in the CLI.

## Activity and proof

Refresh to reload up to 50 sessions for the current project. Select Repairs to
see recovery, SafeFix and patch events. The timeline lists up to 50 recorded
events per session in audit order. A completed session alone does not prove a
repair. A created session could be interrupted. Empty history is legitimate.
The dashboard and CLI must use the same project and private account.

Choose Check evidence on a repair session. The loopback POST /api/agent-proof
uses the existing bearer token, exact host and origin, an empty body and
one X-CodeGuard-Session header. It shares the existing busy lock and verifies
the project identity before and after reading. The result contains only the
bounded session summary. It runs no tests, loads no grants and writes no
patches. The displayed result is a point observation. Recheck after changes.
A matching restoration receipt still means the repair failed. Diagnosis,
declined work and older SafeFix sessions may lack a receipt. Missing evidence
never authorizes publication. Demo fixtures use separate temporary storage.

## Offline chart

From the checkout with the existing Windows environment active, create a
fresh local file. Use a new filename for every run you want to keep.

```powershell
$target = Join-Path "$HOME\Downloads" ("CodeGuard-" + [guid]::NewGuid() + ".json")
python -B -m benchmarks --json | Set-Content -Encoding utf8 $target
Write-Host $target
```

Choose Open JSON in Agent workspace. File contents stay in browser memory
and clear when leaving the page. The reader accepts a single offline.v1 run
up to 64 KiB, checks the 20 ordered cases, statuses, timing bounds and overall
counts, then recalculates group and overall metrics. A local report is unsigned.
Charts show nearest-rank median and p95 across all cases, including failures.
A failed benchmark can still produce a useful report. No live verification.

## Validation

Run python -B -m pytest -q -rs tests/test_dashboard_agent.py plus existing
dashboard tests. With Node 22.19 and the current suite run the following.

```powershell
python -B -m benchmarks --json | node --experimental-strip-types dashboard/agentMetrics.test.mjs
npm --prefix dashboard run build
```

Check narrow and wide views, filtering, stale evidence, invalid JSON, refresh,
and the existing command approval flow locally. No new package is required.
