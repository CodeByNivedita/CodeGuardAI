# Repository agent integration validation

Validated against the supplied project source in a Linux workspace with
Python 3.12 and Node 24. No GitHub account credentials, OpenAI keys, Docker
trust enrollment or remote publishing were used.

| Check | Observed result |
|---|---|
| Existing project plus new tests, full pytest suite | 1,885 passed, 27 skipped, 2 dependency deprecation warnings, 38 subtests passed |
| Focused parser and GitHub import/approval tests after final minor coverage-label change | 29 passed |
| TypeScript and Vite production build | Passed; third-party directive warnings only |
| Headless Chromium UI with a simulated public GitHub archive | Connected and scanned automatically; 9 findings from 8 source files; selected JS finding; reviewed diff and approved candidate; candidate history displayed; no uncaught browser errors |
| Python 3.14 Windows x64 dependency availability | Downloaded compatible binary wheels for all dashboard requirements; not a Windows execution test |

The parser tests use real source text and actual AST/tree-sitter parsers.
The API tests use locally supplied ZIP archives, commit-pinned blob
fixtures, and explicit approval/decline. The browser test uses the actual
built dashboard, HTTP server and approval websocket with a locally
simulated GitHub download. Existing runtime repair integration tests
simulate Docker and model responses where appropriate.
Live GitHub network, actual paid cloud repair, real Docker project tests,
Windows execution and GitHub CI service were not verified in this
workspace. The static candidate verifier is not a runtime test.

## Verify on a new Windows checkout

Run from the extracted CodeGuardAI folder:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]" -r dashboard/requirements.txt
npm --prefix dashboard ci
npm --prefix dashboard run build
.\.venv\Scripts\python.exe -m pytest -q tests/test_multi_scan.py tests/test_import_agent.py
.\.venv\Scripts\python.exe -B -m dashboard.server
```

Open the private local URL printed by the server. Use a small public
GitHub repository initially. Check the commit, scan coverage, and finding
status. Approve a candidate only after reviewing the diff. Save the
candidate folder and verification receipt before temporary-file cleanup.
