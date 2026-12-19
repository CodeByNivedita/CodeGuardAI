# MVP readiness and verification

**Scope:** local, supervised Python demonstration. A passing run covers
the offline scenario only. It cannot approve deployment, pushing or release.

| Area | Evidence and limits |
| --- | --- |
| Unified workflow | Local Ask, explicit repair intent, refusal and controlled application on a disposable fixture |
| Model, consent and worker | Simulated in the launcher. No live provider or integrated Docker claim |
| Proof | Local receipt checks, including rejection of the simulation format by the regular reader |
| Benchmarks | Six Ask, four safety, six repair and four proof scenarios. Unsigned local results |
| Dashboard | Windows build and session timeline and chart views exercised during dashboard development. Recheck after changes |
| Packaging | Earlier Windows wheel and clean CLI smoke checks passed. Rebuild the current revision separately |
| Hosted CI | Check the current pull request. The launcher cannot observe GitHub Actions |
| Publication | Blocked. Independent pinned Gitleaks, integrated Docker and release authorization remain pending |

## Local report contract

Run `python -B -m scripts.mvp_demo --json` from the trusted checkout.
The unsigned codeguard.mvp.v1 report contains fixed stage names, outcomes,
pending live checks and nested benchmark data when available. It omits
private IDs, raw errors, credentials, approval tokens and project paths.
Use --benchmark-json for the separate dashboard schema. Each invocation
runs the suite again. No report is persisted by default.

The launcher stops after a failed stage. SKIPPED means a preceding stage
did not pass. FAIL marks an unmet expectation, ERROR an unexpected exception,
and BLOCKED an intercepted operation. A blocked benchmark case also fails the
suite. Exit 0 means OFFLINE_PASS, 1 incomplete, 2 unsupported arguments and
130 a cancellation reaching the launcher. Discard partial output after failure.
The script temporarily intercepts common process and network entry points in
a standalone interpreter. These test doubles do not isolate untrusted code.
Never embed the harness in a service or run it alongside a live session.

## Maintainer verification

From a trusted, activated environment, run the focused checks first.

```powershell
python -B -m pytest -q -rs tests/test_mvp_demo.py tests/test_mvp_validation.py
python -B -m scripts.mvp_demo
npm --prefix dashboard run build
```

Run the full regression with the existing approved child-only runtime and
live opt-ins off. Check the staged changes, current CI job, dashboard and
wheel independently. Record the exact revision, skips and failures for each
run. Review [packaging](MVP_PACKAGING.md), [security](SECURITY.md) and
[real verification prerequisites](VALIDATION.md) before any live operation.
