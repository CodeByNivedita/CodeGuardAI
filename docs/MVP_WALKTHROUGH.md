# Three-minute CodeGuard AI walkthrough

Use a trusted checkout and existing environment. Work from the repository
root. Close unrelated tabs and keep private links and terminal history out
of screen sharing.

## 1. Show the safety boundary

Run the following from PowerShell.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.mvp_demo
```

Explain that the fixture contains an addition function returning a minus b.
The first check rejects a mixed instruction and declines a test request.
The next check uses local Ask and a supervised repair simulation. Four
simulated reviews cover discovery, planner consent, candidate testing and
application. The demo checks the corrected bytes and the original tests.
Production format verification rejects the simulated proof.

To type the approvals yourself, run the separate interactive demonstration
in a private terminal. It still uses simulated provider and worker responses.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.agent_demo --interactive
```

## 2. Show a result the audience can inspect

The following starts a new run. It creates one dashboard-compatible file
in Downloads only after success. Each run has its own timings.

```powershell
$run = & .\.venv\Scripts\python.exe -B -m scripts.mvp_demo --benchmark-json
if ($LASTEXITCODE -ne 0) { throw "Offline checks incomplete." }
$file = Join-Path "$HOME\Downloads" ("CodeGuard-" + [guid]::NewGuid() + ".json")
$run | Set-Content -LiteralPath $file -Encoding utf8
Write-Host $file
```

Open the built dashboard with the command in the README. Navigate to Agent
workspace and choose Open JSON. Explain the four groups and point out one
median and one p95. Timings include fixture setup and cleanup. The readings
are local observations. A 100% result only covers these 20 cases.

## 3. Explain historical proof

Choose a project repair session if available. Select Check evidence.
PROPOSAL means a separately checked candidate. APPLIED means the recorded
post-check passed. RESTORED means a failed change was rolled back.
An older or declined session can have no receipt. Refresh after external
changes and recheck. Do not present unrelated history as this demo run.

## Troubleshooting

| Symptom | Next check |
| --- | --- |
| Missing module | Verify the checkout root and interpreter. Run pip check in the intended environment. |
| INCOMPLETE | Read the failing stage. Use the focused tests in MVP_STATUS.md. Do not retry a real patch automatically. |
| JSON rejected | Use the benchmark export above. The full readiness report has a different schema. |
| Empty history | Check the project and audit account. The temporary demo has a separate store. |
| Dashboard unavailable | Check the frontend build, local port 8765 and private launch link. |
| Stale proof | Inspect the workspace and prior audit before requesting fresh checks. |
