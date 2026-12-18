# Smart Terminal repair

Use the existing trusted environment. From a trusted disposable fixture run
`codeguard shell` for local use or `codeguard shell --cloud` for proposals.
The standalone discovery and recovery commands are unchanged. The shell uses
the existing configured model, pricing and TestGuard image. Invalid pricing
or model configuration leaves the shell local. Missing credentials or unknown
billing can stop provider use. Check configuration privately before retrying.

| Input | Effect |
| --- | --- |
| ask Why might addition fail? | Inspect local expression and assertion count. No execution or cloud. |
| do diagnose addition | Ask permission to reproduce and confirm in Docker. |
| do जोड़ की गलती ठीक करो | Request a proposal. No publication. |
| do addition ka bug diagnose karo aur verified fix dikhao | Review the diff and verify in isolated Docker. |
| do apply the verified fix for addition | Recompute from current bytes, then offer publication. |
| do addition ka verified fix apply karo | Same independent application review. |
| do जोड़ का सत्यापित सुधार लागू करो | Same review in Hindi. |

Bare requests stay local for repair. Git and repository advice retain their
existing routes. Use one complete supported phrase. English and Hinglish
support addition, subtraction, multiplication, division and comparison.
Hindi uses जोड़, घटाव, गुणा, भाग and तुलना. See terminal_repair.FORMS for
exact variants. Negations, quotes and mixed repair instructions have no
execution route. The named operation describes intent. It cannot establish
that a module implements that operation. Check the scope before approving.

Only the Feature 21 fixture grammar is supported. See TEST_DISCOVERY.md.
One two-line Python function, 2–32 simple assertions and exactly one
reproducible failure with passing controls are required. Static evidence
needs a readable supported fixture and the configured image identifier.
Inspect the implementation and tests yourself before approving a run.

Each prompt requires its fresh code. Enter declines. A single Docker approval
covers discovery and confirmation. The separate paid review shows the fixed
operation goal and source sent to OpenAI. No test text is sent. Up to two
proposals share the session planner budget with Git. The model hypothesis
is untrusted. Only approved candidates run. Publication requires explicit
apply intent and approval of the exact bytes. Review rollback separately if
the post-check fails. A declined rollback can leave an unverified edit.
Check the workspace and use `codeguard patch-recover` from the same root
and audit store for pending publication. See SAFE_PATCH.md.

The terminal resumes after ordinary outcomes, including declined approval,
provider failure and cancellation. EOF, oversized input, lost terminal or
session expiry can end it. Keep runtime and audit details private.
Passing selected checks does not prove general correctness.

## Windows verification

From the repository root run the following commands individually. Stop on
failure. The demo uses the actual interactive loop with a temporary project
and audit store removed on exit. Type the displayed requests one at a time,
including the final Ask and exit. Review every prompt. The first three demos
use real Docker and a simulated model, even when consent text mentions cost.
Rollback simulates lost post-check evidence after Docker succeeds.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs tests/test_terminal_repair.py tests/test_intelligent_shell.py tests/test_smart_terminal.py tests/test_discovery.py tests/test_recovery.py tests/test_safe_patch.py tests/test_testguard.py
.\.venv\Scripts\python.exe -m pytest -q -rs
.\.venv\Scripts\python.exe -m codeguard.cli discover-repair --help
.\.venv\Scripts\python.exe -m codeguard.cli recovery-agent --help
.\.venv\Scripts\python.exe -m scripts.terminal_repair_demo proposal
.\.venv\Scripts\python.exe -m scripts.terminal_repair_demo apply
.\.venv\Scripts\python.exe -m scripts.terminal_repair_demo rollback
```

For an optional paid proposal use
`.\.venv\Scripts\python.exe -m scripts.terminal_repair_demo proposal --live`.
The verifier expects exactly one candidate with the example return a + b,
line 4, test_zero protected, and unchanged test bytes. A different valid
expression or retry may require manual review. Never share credentials.
