# Feature 16 · Smart Terminal 2.0

Smart Terminal gives local repository advice in English, Hindi and Hinglish. It shares one deterministic question matcher and evidence renderer between the CLI and dashboard. Use it to find recovery candidates and identify what to verify before a release.

## Apply the feature ZIP

Extract the archive into a temporary folder first. The files inside the ZIP are relative to the repository root. From PowerShell in the existing Feature 16 checkout, set the extracted folder path and copy the supplied files in place.

```powershell
$featureFiles = 'C:\path\to\extracted-feature16'
foreach ($folder in 'codeguard', 'dashboard', 'docs', 'tests') {
    Copy-Item -LiteralPath (Join-Path $featureFiles $folder) -Destination . -Recurse -Force -ErrorAction Stop
}
```

Use the existing Windows virtual environment and dashboard dependencies.

## Use

```powershell
.\.venv\Scripts\python.exe -m codeguard.cli shell
.\.venv\Scripts\python.exe -m codeguard.cli ask "Where does this app start?"
.\.venv\Scripts\python.exe -m codeguard.cli ask "यह ऐप कहाँ से शुरू होता है?"
.\.venv\Scripts\python.exe -m codeguard.cli ask "Ye app kahan se start hota hai?"
.\.venv\Scripts\python.exe -m codeguard.cli ask "local imports: codeguard/cli.py"
```

The shell accepts bare questions and the same questions prefixed with `ask`. In the dashboard Command Center, select **Ask repository · Local**. The existing Ask mode is for consented cloud chat. Use `shell --cloud` for existing Git planning in the same terminal. Repository questions recognized by the CLI still go through the local path first.

| Intent | English | Hindi | Hinglish |
| --- | --- | --- | --- |
| Summary | Project summary | प्रोजेक्ट का सार बताओ | Project ka summary batao |
| Entry candidates | Where does this app start? | यह ऐप कहाँ से शुरू होता है? | Ye app kahan se start hota hai? |
| Import evidence | Local imports | लोकल इंपोर्ट दिखाओ | Local imports dikhao |
| Verification gaps | Next checks | आगे क्या जाँचूँ? | Aage kya check karun? |

The matcher accepts a bounded set of phrases and shows suggestions for unsupported questions in local mode. Attach `: relative/label` to scope a supported phrase. Component names and source labels come from current evidence. Use forward slashes and the full label if a basename is ambiguous. Use `.` for the root component. Labels select report rows after the scan. The approved active root determines what can be read.

## Evidence and security

- Each supported question requests a fresh bounded scan. Code Intelligence uses Repository Doctor for inventory and uses its isolated AST worker for supported Python files. Output includes declaration signals or relative source locations with available lines, fixed rules and status. The terminal displays up to 12 evidence rows and indicates coverage, omitted evidence count and truncation.
- A candidate can guide a later recovery check. Static analysis leaves startup, dependency installation, tests, builds and release readiness unverified. JS and TypeScript coverage comes from inventory. A scan is read-only and can return partial coverage. Source can change after scanning, so refresh by sending the question again.
- The authenticated local WebSocket `repo` turn accepts text up to 256 characters. The request cannot select a filesystem root or attach cloud or chat context. The dashboard pins the active root identity and uses its existing operation lock. The ordinary dashboard state refresh never starts an analysis. Local evidence and questions are ephemeral and stay outside provider calls and cloud history.
- **Cancel request** closes the local client turn and discards its result. An in-flight bounded read may finish under the existing operation lock. New requests receive a conflict while that worker is active. Changing the prompt, changing mode or submitting a new question clears the prior display.
- The repository advice path never produces an execution plan. The existing independent authorization, confirmation, runtime checks, permits and audit still apply to the registered Git status and current branch operations.

## Verify on Windows

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_smart_terminal.py tests/test_intelligent_shell.py tests/test_dashboard_advice.py
.\.venv\Scripts\python.exe -m pytest -q -rs
npm.cmd --prefix dashboard run build
```

For a dashboard smoke check, run the existing dashboard against a disposable Python fixture. Compare the entry candidate in all three languages, then submit an invalid label and confirm that the previous evidence clears. Exercise Cancel during a scan and verify the old answer stays out of the panel. Reuse approved runtime settings for platform-dependent Git checks.
