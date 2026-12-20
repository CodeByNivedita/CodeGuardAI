# Feature 10 · Intelligent Shell
Nivedita Kasaudhan · CodeGuard AI

## Run
Use the trusted installation from the project root in an interactive terminal.
Follow COMMAND_GUARD.md for the model, rates and key, LLM.md for privacy
and ORCHESTRATOR.md for the private pinned runtime. Never put keys in the project.
Run codeguard shell --cloud only if you consent to sending normalized requests
to OpenAI and possible charges even on declined plans. Without --cloud it exits 3.

    help
    Which branch am I on?
    ask गिट की स्थिति बताओ
    do mera git status dikhao
    exit

Bare text and ask only suggest. English, Hindi and Hinglish support uses the
existing limited vocabulary. For do, check the exact Git template, risk and
project before typing the six displayed hex characters. Enter declines.
Each preview generates a fresh random challenge to discourage queued approvals.
Use a trusted terminal. This cannot authenticate the operator or protect against
terminal automation. Input and output must both be interactive.

## Safety and limits
One fixed project and one CommandGuard per shell. Each do opens its own
required audit session. Confirmation requests policy evaluation. DENY and
REQUIRE_APPROVAL both stop execution. Only git status and git branch --show-current
are eligible, with existing registry, runtime, permit and output checks.
No command fallback, transcript storage or history sent to the model.
Terminal scrollback can retain visible text. Never type secrets.

Default shared planner limits are three provider calls, 15000 tokens,
500000 micro-USD estimated cost and 600 seconds. Declines consume planning
usage. Restarting starts a new budget. The shell accepts at most 100 turns
including blanks and help. Time is checked at turn boundaries and before
dispatch by CommandGuard. An idle read may wait past expiry. Input must be
printable, newline terminated and at most 261 characters (request up to 256).
Use exit, quit or EOF at a prompt for 0. Ctrl+C there returns 130.
A refused or invalid request can be corrected. Budget exhaustion returns 5,
conflict 6 and uncertain outcomes 1. EOF or interruption during approval
stops the session. Check codeguard history before retrying. No automatic retry.

## Validation
Base develop e2bbe5d, PR #14. On Windows use the original isolated test
runtime and independent pins. Run from the activated project environment.

    python -m pytest tests/test_intelligent_shell.py -q -rs
    python -m pytest -q -rs
    git diff --check

Tests mock cloud calls and process execution. Verify the interactive preview
and cancellation manually with explicit cloud consent before live dispatch.
Windows validation and Phase 2 acceptance remain open.
