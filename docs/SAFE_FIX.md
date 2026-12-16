# SafeFix AI · Feature 13

Nivedita Kasaudhan · CodeGuard AI · base b9d33bf · feature/safe-fix

## Upgrade an existing uncommitted SafeFix installation

Stay on feature/safe-fix at b9d33bf. Stop the server. If your only changes are from
the earlier SafeFix ZIP, skip the fresh installation section and run this in PowerShell.
The ZIP replaces the eleven feature files. Preserve any custom edits separately.

```powershell
Expand-Archive -LiteralPath "$HOME\Downloads\CodeGuardAI-AutoFix.zip" -DestinationPath . -Force -ErrorAction Stop
```

Proceed to Test on Windows. You can reuse installed dependencies.

## Fresh installation from the repository root

Keep this ZIP in Downloads. Use PowerShell on a clean checkout with the existing .venv.
If any check fails, stop and review the checkout. The patch replaces six tracked files.
No dependencies were added. Do not overwrite untracked files.

```powershell
$ErrorActionPreference = 'Stop'
if (git status --porcelain) { throw 'Working tree has changes' }
git switch develop
if ($LASTEXITCODE) { throw 'Cannot switch' }
git pull --ff-only origin develop
if ($LASTEXITCODE -or (git rev-parse HEAD) -ne 'b9d33bf32107c047c01c811c41b864931fa2c4c0') { throw 'Check baseline before installing' }
git switch -c feature/safe-fix
if ($LASTEXITCODE) { throw 'Check branch' }
Expand-Archive -LiteralPath "$HOME\Downloads\CodeGuardAI-AutoFix.zip" -DestinationPath . -Force
git status --short
```

Expect six modified and five new files. Check the list below before staging.

## Test on Windows

Start Docker Desktop with Linux containers. Restore your previously approved CODEGUARD_SANDBOX_IMAGE
and the three existing test settings CODEGUARD_TEST_RUNTIME, CODEGUARD_TEST_GIT_SHA256 and
CODEGUARD_TEST_DLL_SHA256. Never generate trust pins from the binaries being checked.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]" -r dashboard/requirements.txt
npm --prefix dashboard ci
npm --prefix dashboard run build
$env:CODEGUARD_DOCKER_TEST = '1'
python -m pytest tests/test_safe_fix.py -q -rs
python -m pytest -q -rs
```

Check every result before continuing. The focused suite has 52 cases including two live Docker checks
with a fake provider. Expected full count on the previously reported Windows setup is 1362 passed
and one POSIX skip. This is a prediction. Check skipped reasons and failures.

## Dashboard smoke test

Use `python -m dashboard.server` with cloud settings absent for local-only checks.
For AI, restore CODEGUARD_LLM_MODEL and verified CODEGUARD_LLM_INPUT_RATE and
CODEGUARD_LLM_OUTPUT_RATE (integer micro-USD per million tokens). Use a model supporting
Chat Completions JSON mode. Run `python -m dashboard.launch` and enter the key at the hidden prompt.
Keep the printed private link local. See docs/DASHBOARD.md and docs/SANDBOX_GUARD.md.

1. Select AutoFix Agent and paste `raise RuntimeError()`. Click AutoFix and review the scope.
   After approval syntax should pass with no API call or execution.
2. Paste the example below and choose a language. Cancel the initial approval. Verify no Docker or AI work.
3. For a paid test, submit again. One approval covers only this snippet, pinned image, selected language
   and a maximum of three OpenAI calls. Only syntax failures trigger generation. The agent checks each
   candidate automatically. A repeated invalid suggestion, provider error or uncertain Docker result stops work.
   Review the highlighted changes, copy before accepting and check the clipboard.
   Accept and Reject record decisions without editing files. Final review expires after 60 seconds.
4. Confirm History shows AUTOFIX_APPROVED, USAGE for paid calls and the final decision. Check Usage.
   For per-step confirmation or a chance to decline cloud transfer after local diagnosis, select SafeFix · Manual.

```python
if True
    print("hello")
```

## Contracts and limitations

- dashboard/server.py adds authenticated /turn modes autofix and fix with text and optional language.
  Cloud and chat flags are forbidden for this mode. Every approval uses a fresh 60-second ticket.
  dashboard/src/main.tsx, src/FixReview.tsx and src/style.css add the mode, live timeline,
  comparison dialog, clipboard control and history label.
- codeguard/modules/safe_fix.py exposes run_fix(source, language, controller, guard, *, confirm, emit, automatic=False).
  It reuses SandboxGuard's independent authorize and check adapters for the original and each candidate.
  Limits remain 1800 characters and 4096 UTF-8 bytes. The five-minute window gates new requests and
  Docker checks. Uncertain cleanup, timeouts, invalid responses or audit failures stop the flow.
- codeguard/modules/command_guard.py adds suggest_fix through codeguard/llm/planner.py Planner.repair.
  codeguard/llm/repair.py encodes the request and validates Candidate(cause, code).
  Only an explicit syntax failure enables generation. Each of up to three attempts sends the original
  snippet, line numbers, language and attempt information within the approved scope. No prior chat or files.
  Shared dashboard ceiling of ten calls, 600 seconds, 15000 tokens and estimated USD 0.50.
  Each request reserves input and up to 1600 output tokens. Billing can differ.
- codeguard/storage/models.py adds AUTOFIX_APPROVED, SAFEFIX, FIX_CONSENT, FIX_ACCEPTED and FIX_REJECTED.
  Expired final reviews count as rejection. Usage and syntax markers share the same SQLite session.
  Older readers may reject unfamiliar events. Source, diffs and explanations are ephemeral.
- tests/test_safe_fix.py covers these boundaries. docs/SAFE_FIX.md is this guide.
  Detection runs on submission after approval. No editor monitoring, host evaluation, shell,
  project access, patch application or runtime verification. The model can be wrong, change behavior,
  or produce unsafe code. Review manually. Language choice guides generation and is not guaranteed.
  Privacy filtering is conservative and imperfect. Use only non-sensitive snippets.

## Review and PR

After successful Windows testing, inspect the diff and stage only the eleven files above.

```powershell
git add -- codeguard/llm/planner.py codeguard/llm/repair.py codeguard/modules/command_guard.py codeguard/modules/safe_fix.py codeguard/storage/models.py dashboard/server.py dashboard/src/main.tsx dashboard/src/FixReview.tsx dashboard/src/style.css docs/SAFE_FIX.md tests/test_safe_fix.py
git diff --cached --check
git diff --cached
```

After review, commit and push separately.

```powershell
git commit -m "feat: add consent-based SafeFix AI syntax review to dashboard"
git push -u origin feature/safe-fix
```

Open a PR into develop. After merge, verify clean synchronized develop, confirm the PR and
rerun the suite. Update the external PROJECT_STATE.md with actual commit, PR and test evidence
then select the next feature. TestGuard remains a roadmap proposal.
