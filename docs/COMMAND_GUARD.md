# Feature 09 · CommandGuard

Nivedita Kasaudhan

## Try it

Run from the activated trusted installation. Without --cloud the CLI exits 3 before contacting a provider. For offline tests use the same isolated Windows runtime and pins described in ORCHESTRATOR.md.

    python -m pytest tests/test_command_guard.py -q
    python -m codeguard.cli ask "Which branch am I on?"

For live use, set CODEGUARD_LLM_API_KEY through a trusted environment secret manager. Set CODEGUARD_LLM_MODEL to a compatible Chat Completions model and CODEGUARD_LLM_INPUT_RATE and CODEGUARD_LLM_OUTPUT_RATE to verified positive integer micro-USD per million tokens. See LLM.md for pricing assumptions. The CLI uses api.openai.com. Never load settings from the target repository. Each --cloud invocation permits sending normalized request text and can incur charges even if execution is refused. Avoid sensitive input.

    python -m codeguard.cli ask --cloud "Main kis branch par hoon?"
    python -m codeguard.cli do --cloud "गिट की स्थिति बताओ"

Ask prints a suggestion without opening history or issuing a permit. Do starts a private audit session, records available usage and shows the target, exact Git template and disclosure risk. Confirm interactively to request policy evaluation. A redirected terminal or refusal cancels execution. A missing trusted runtime, hard denial or unmet policy approval still blocks execution. Only git status and git branch --show-current are supported.

## Backend

Reuse codeguard.modules.command_guard.CommandGuard(settings, send=None) per logical session. ask(text) and do(text, controller, confirm=trusted_callback) return Outcome. The callback must display the preview and obtain fresh local consent. Never pass a client approval field. Only literal True continues. Orchestrator.run_action(None, prepare=...) owns the session and rechecks the registry and policy before permits. Planner.propose(text, audit=(store, sid)) binds usage for this call without resetting counters. A constructor audit cannot be overridden.

Exit codes are 0 for suggestion or success, 1 for uncertain failure, 2 for invalid or unclear requests or configuration, 3 for privacy or denial, 4 for refusal, 5 for budget exhaustion and 6 for session conflict. Check history after uncertain outcomes. No automatic retries. Limits are in memory per instance, not cumulative across CLI processes. Ask usage is ephemeral. This feature has no mutation approvals, shell or dashboard. Tests use synthetic provider responses and a controlled executor.
