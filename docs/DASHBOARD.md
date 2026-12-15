# CodeGuard AI local dashboard
Nivedita Kasaudhan · React dashboard branch · baseline a2697f1

## First launch on Windows
Use the trusted CodeGuardAI checkout on feature/react-dashboard and the activated project virtual environment. Extract the patch into the repository root. Keep dashboard separate from codeguard. No existing source file needs replacement. Use Node 22.19 or compatible, npm and the existing Python project dependencies. Run from the repository root in PowerShell.

~~~powershell
python -m pip install -r dashboard/requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency install failed" }
npm --prefix dashboard ci
if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
npm --prefix dashboard run build
if ($LASTEXITCODE -ne 0) { throw "Dashboard build failed" }
python -m dashboard.server
~~~

Open the full private link printed in the terminal. Keep it private. The link fragment contains this launch's access token. The page removes the fragment and keeps the token in tab session storage. Close the tab and stop with Ctrl+C after use. Subsequent launches only require python -m dashboard.server. A restart requires a new link. No Vite development server is needed.

## What to try
1. Use Git status or Current branch to preview a local read-only operation. Cancel first and check History. Confirmation requests a new independent policy decision. It cannot override denial or missing runtime configuration. See docs/ORCHESTRATOR.md for the existing private pinned Windows Git runtime. The dashboard never provisions trust. Run codeguard init if private history has not been initialized.
2. For natural language, configure the trusted backend environment as in docs/COMMAND_GUARD.md and docs/LLM.md before starting Python. No credentials in frontend files or screenshots. Enable the consent checkbox. Ask "GitHub mein repo kaise banaye?" for developer advice. Do requests a preview and confirmation. AI availability indicates configuration only. Actual provider availability and charges depend on the provider. Filtered requests may cost money even if cancelled.
3. Expand a session in History. Usage covers recorded events from the latest 50 sessions, not full provider billing. Dashboard Ask records counters and session status only. A dash means unavailable or unrecorded. Refresh to fetch external CLI changes. Policy is a snapshot. Missing private configuration may show Unavailable.
4. For verification run python -m pytest -q -rs in the original pinned test environment. Run python -m pytest tests/test_dashboard.py -q for the dashboard tests. The dashboard test module skips if optional test dependencies are absent.

## Boundaries
Only launch trusted source and built assets. Bind is 127.0.0.1 port 8765. Do not expose through a proxy, tunnel or shared host. The local user, browser and extensions are trusted. GET /api/state uses bearer auth. WebSocket /turn checks host, origin and the launch secret, then accepts one typed request. Only the two fixed Git templates or CommandGuard proposals can reach Orchestrator.run_action. The one-use preview ticket expires after 60 seconds. Closing before approval cancels the request. After confirmation, connection loss cannot guarantee cancellation. Inspect history before retrying. No general shell, project switching, model credentials or arbitrary argv are exposed by the API.

One shared CommandGuard per server process uses the existing planner limits including up to 10 cloud requests, 15,000 tokens, an estimated USD 0.50 and 600 seconds from startup. Reloading tabs does not reset these. This local dashboard has a separate budget from the CLI. Only one active request is allowed. Output and previews are ephemeral. New chat removes the visible transcript and the current chat context. Use a trusted local display because names and paths may appear. This feature does not implement SandboxGuard or provide multi-user authentication.

## Developer Ask upgrade

After building, run python -m dashboard.launch from the repository root in the activated environment for a hidden key prompt. Set CODEGUARD_LLM_MODEL, CODEGUARD_LLM_INPUT_RATE and CODEGUARD_LLM_OUTPUT_RATE in your trusted PowerShell session first. Rates are positive integer micro-USD per million tokens. Confirm your current model rates before use. The launcher supplies the key to Python for the running process. Never commit secrets. Open the new private link and enable cloud consent only when ready.

Ask gives plain-text advice about programming, debugging, Git and GitHub. Try "GitHub mein repo kaise banaye?" followed by "Usme README kaise add karu?" Use Shift+Enter for multiline examples. The assistant cannot see project files or execute code. Review suggestions independently. Local buttons and Do remain restricted to Git status and current branch. CLI behavior is unchanged.

Consent permits sending up to 1,800 characters of the current question and up to three recent successful Ask pairs to OpenAI. Large contexts drop older pairs. No automatic file reads for prompts, command output, policy or Do context. Local privacy checks block typical credentials, URLs, private paths and long IDs, and may also reject benign content. Detection is imperfect. Only use public or anonymized text. Responses can be withheld after a billed call. Provider retention is independent of local storage.

The server keeps at most ten chat contexts in memory until cleared, evicted or stopped. Page reload starts a fresh conversation but does not delete prior server memory. New chat clears the current conversation without resetting shared spend limits. After ten minutes or budget exhaustion, check usage before deliberately starting another session. A timeout or unknown usage stops further billing attempts. The backend does not retry. The Usage page shows validated counts and estimated cost for audited dashboard Ask and Do requests. No historical Ask data is backfilled.
