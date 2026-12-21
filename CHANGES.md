# CodeGuard AI — changed files only

Unzip over the root of your checkout (the folder with `codeguard/`, `dashboard/`
and `tests/`). Only the ten files below are replaced; nothing else is touched.

```powershell
Expand-Archive CodeGuardAI-changed.zip -DestinationPath . -Force
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -B -m dashboard.server
```

`check_provider.py` sits at the root and is a diagnostic you run by hand; it is
not imported by anything.

## Verified

```
pytest                       2174 passed, 33 skipped
6 features x 2 rounds        PySnooper, python-slugify, humanize, local workspace
10 consecutive Fix Bug runs  python-slugify
a real two-hunk fix          python-slugify, end to end through run_task()
blocks in any of the above   0
```

## What was wrong, and what changed

Every bug here had one shape: something is created once, used once, and never
refilled, so the dashboard worked for a short while after a restart and then
refused everything. Each fix has a test that fails without it.

### 1. The audit session was never closed
`dashboard/task_agent.py`

A task opened a history session and never finished it. The history database
has a unique index over active sessions per project, so the next task could
not start one: `HistoryError`, shown as "Local audit history could not be
opened. Check %LOCALAPPDATA%\CodeGuardAI permissions" — which was never the
cause. `_open_audit` now clears a stale session the way `safe_patch` already
did, and `_close_audit` closes this task's session on every exit path.

### 2. The AI budget was per server, not per task
`codeguard/llm/planner.py`, `codeguard/modules/command_guard.py`

Calls, tokens, spend and a ten-minute clock were set once when the server
started. The second task of a run, or any task more than ten minutes after
launch, was refused as `budget_exhausted` before anything was sent. One failed
call also latched the planner shut for the life of the process.
`begin_task()` opens a fresh window for each separately approved task.

### 3. One request spent a whole task's token allowance
`codeguard/llm/planner.py`

The pre-call check counted one token per byte — about four times the truth —
so a full-size request booked ~12,700 of the 15,000 token allowance and the
validation retry inside the same task was refused. The booking now uses a
realistic estimate. The byte-based ceiling still guards the provider's
reported usage after the call, and actual usage still replaces the estimate,
so the limits in `settings` bound real spend exactly as before.

### 4. Provider failures all looked identical
`codeguard/llm/provider.py`, `codeguard/llm/planner.py`,
`codeguard/workflow/orchestrator.py`

`raise OSError` threw the HTTP status away, so a rejected key (401), a wrong
model name (404), rate limiting (429) and no network all surfaced as
`unavailable`. The cause now travels to the UI as `unavailable: provider
returned HTTP 401`. `budget_exhausted` is a local limit and no longer tells
you to go and check your billing.

### 5. A split file could not be edited
`dashboard/task_agent.py`

Retrieval shares a large file as several rows. The validator kept only the
last one, so an anchor the model took from any earlier chunk was refused as
"Exact old snippet is not present in shared source" — on most real
repositories, for every task that edits a big file. All chunks are kept now,
and a numbered edit resolves against whichever chunk contains those lines.

### 6. A repeated anchor could not be placed
`dashboard/task_agent.py`

A helper whose signature appears twice in one file is ordinary. The model sees
one window of it, but the validator searched the whole file, found two
matches and refused: "Edit anchor missing or ambiguous". The window now
decides which occurrence was meant. An anchor that repeats inside the window
itself is still refused, because there the model really was ambiguous.

### 7. A change task could be shown only test files
`codeguard/intelligence/hybrid.py`

Tests are protected from edits, so a packet of pure tests cannot produce any
accepted edit however good the model is — and on a vague prompt that is what
retrieval returned. A change task now pulls in the implementation those tests
exercise, falling back to the best ranked editable source. It sits in its own
tier ahead of tests, because the payload is trimmed from the end and leaving
it last threw away the one source that mattered. When nothing editable exists
at all, the packet says so instead of leaving the model to fail silently.

### 8. An imported repository expired while in use
`dashboard/task_agent.py`, `dashboard/import_agent.py`

The one-hour window ran from the moment of import, so a session being worked
on steadily still died exactly one hour in with "Import expired. Reconnect."
The window is idle time now: an abandoned session is still let go, an active
one is not.

### 9. A leaked lock could wedge the dashboard
`dashboard/task_agent.py`, `dashboard/import_agent.py`

The busy lock was handed back inside the worker. If anything failed between
taking it and starting that worker, it was never released and every later
task answered "Dashboard busy. Try again." It is now released on every path.

### 10. A second edit to the same file was rejected outright
`dashboard/task_agent.py`

A real fix often touches two spots in one file — a constant near the top and
the logic that uses it further down. The validator treated a file's second
edit as a "duplicate edit path" and blocked the whole proposal, even though
both hunks were legitimate and did not overlap. This is what stopped the
`python-slugify` issue #222 run with "Stopped — Protected or duplicate edit
path."

Several edits to the same file are now merged into one candidate: each one
is applied on top of the file as the edits before it in the same proposal
left it, so two honest hunks both land. A second edit still cannot overlap
the first (it is refused, the same safe "ambiguous" message as any other bad
anchor, never silently merged wrong), and two edits that both try to create
the same brand-new file are still refused. Confirmed end to end on
`python-slugify`: a two-hunk Fix Bug proposal now reaches `CANDIDATE` instead
of being blocked, with both edits present in the staged file.

## New tests

* `tests/test_no_blocks.py` — each of the six features run repeatedly, a failed
  task not blocking the next, split files, repeated anchors, retrieval always
  offering an editable source, the idle window, two edits landing in one
  file, and a second new-file creation still being refused.
* `tests/test_task_budget.py` — per-task budget windows, the in-task retry at
  full payload size, and provider failures carrying their cause.
* `tests/test_workflow_lifecycle.py` — updated the one stop-code mapping test
  whose expected message text changed ("Protected edit path.", no other
  behaviour in that file changed).

## Not changed

Nothing in the Safety Engine, TestGuard, ProofGuard, Safe Patch, policy,
permits or execution packages. Originals are still never modified, every paid
request is still separately approved, and staging still happens in a new
candidate folder.
