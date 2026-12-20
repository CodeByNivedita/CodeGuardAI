# Repository Command Centre upgrade

The six task cards launch a real, typed repository task pipeline in Home and Command center. Existing GitHub import, Python Docker repair, static finding candidates and legacy terminal remain intact.

## Run

1. Stop the dashboard. Install the supplied upgrade into the checkout using Install.ps1. The installer checks all original file SHA256 hashes before copying and creates a backup outside the checkout.
2. Activate the existing Python virtual environment, install `dashboard/requirements.txt` if needed, then run `npm --prefix dashboard run build`.
3. Start `python -m dashboard.launch` with the existing model and pricing environment set, enter the API key privately. For offline static analysis/audit use `python -m dashboard.server`. Open the new private localhost link.
4. Connect a public GitHub repository, then use Fix Bug with an issue number or same-repository issue URL. A full archive import is required for changes. Source-only fallback stays read-only.
5. Inspect the exact source context before approving the budgeted model request. Review its diff and approve candidate staging separately. The original source stays unchanged, and no git push happens.
6. The result provides an actual candidate folder. Remote candidates contain the extracted pinned repository; local candidates contain only changed files. Both include changes.diff and evidence.json with per-file SHA256 values.

## Tasks

- Fix Bug: real GitHub issue lookup; ranked source windows; AI proposes exact grounded source replacements. Blank task may propose the first eligible deterministic static fix without AI.
- Add Feature: bounded existing source changes or new source file with a concrete request.
- Security Audit: static source risk patterns plus language-parser findings, not a comprehensive vulnerability scan; possible false positives.
- Analyse Code: source coverage, frameworks and static findings. No cloud needed.
- Generate Tests: create new test source files; existing tests cannot be overwritten. Specify the framework and desired behavior.
- Refactor Code: bounded behavior-preserving proposal; semantic preservation is not proven by syntax.

All writes use candidate folders, never directly modify the active working tree. Python AST and available tree-sitter language grammars check changed source syntax. The candidate stage verifies written bytes and produces evidence. Runtime tests are **NOT RUN** by this general path; existing eligible Python TestGuard routes remain independently available. Arbitrary dependencies, shells, builds, app execution, commits and publication are deliberately not automatic.

Source selection is bounded; incomplete coverage, filtered credentials, missing dependencies, API cost/time/budget limits and provider refusal can stop a task. Public GitHub issues and source are untrusted; cloud previews may still contain sensitive text that heuristics miss. Do not approve any sensitive payload. Model replies are untrusted and require human review. Use an independently trusted runtime to reproduce and verify behavior before integrating a candidate.

The full actual provider/GitHub/Windows Docker workflow needs verification on the user's workstation. Automated tests use fixtures and mocked API/provider responses.
