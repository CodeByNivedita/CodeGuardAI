"""One task lifecycle for every workflow.

The reviewed build reported outcomes as free-text status strings invented at
each call site: "CANDIDATE STAGED — RUNTIME UNVERIFIED", "NO PATCH PROPOSED",
"Static only.", plus raw exception text. A user could not tell a blocked import
from a failed test from a refused approval, and nothing stopped an optimistic
label from outliving the evidence.

V2 has one state machine and one stop-code table. Every stop carries a reason
and the action that can clear it, so a blocked task always answers "what do I
do now". The table is the contract the UI renders against.
"""
from dataclasses import dataclass, field

# Progress states, in order. A run moves forward only.
IMPORTED = "IMPORTED"
ANALYSING = "ANALYSING"
PLANNING = "PLANNING"
EDITING = "EDITING"
TESTING = "TESTING"

# Terminal states.
VERIFIED = "VERIFIED"            # runtime evidence bound to this exact diff
CANDIDATE = "CANDIDATE"          # staged, statically checked, runtime not proven
REPORTED = "REPORTED"            # read-only task finished (analyse, security)
NO_PATCH = "NO_PATCH"            # finished without proposing a change
BLOCKED = "BLOCKED"              # cannot proceed; a named action can unblock it
FAILED = "FAILED"                # proceeded and did not succeed

ORDER = (IMPORTED, ANALYSING, PLANNING, EDITING, TESTING)
TERMINAL = (VERIFIED, CANDIDATE, REPORTED, NO_PATCH, BLOCKED, FAILED)
STATES = ORDER + TERMINAL

# Only these states may be described to a user as a proven repair.
PROVEN = (VERIFIED,)

LABELS = {
    IMPORTED: "Imported",
    ANALYSING: "Analysing",
    PLANNING: "Planning",
    EDITING: "Editing",
    TESTING: "Testing",
    VERIFIED: "Verified candidate",
    CANDIDATE: "Candidate staged — runtime unverified",
    REPORTED: "Report complete",
    NO_PATCH: "No patch proposed",
    BLOCKED: "Blocked",
    FAILED: "Failed",
}


@dataclass(frozen=True)
class Stop:
    """Why a run stopped, and what clears it."""
    code: str
    state: str
    reason: str
    remediation: str
    retryable: bool = False

    def as_dict(self):
        return dict(code=self.code, state=self.state, reason=self.reason,
                    remediation=self.remediation, retryable=self.retryable)


def _stop(code, state, reason, remediation, retryable=False):
    return Stop(code, state, reason, remediation, retryable)


# Every way a task can stop. Nothing outside this table reaches the user as a
# terminal status, so an unmapped exception becomes INTERNAL_ERROR rather than
# leaking provider or filesystem text.
STOPS = {s.code: s for s in (
    # --- repository and source availability -----------------------------
    _stop("NO_SOURCES", BLOCKED,
          "No supported source files were found in this repository session.",
          "Connect a repository containing Python, JavaScript, TypeScript, Java, "
          "C or C++ sources, or select a different folder."),
    _stop("IMPORT_EXPIRED", BLOCKED,
          "This repository session has expired.",
          "Reconnect the repository from the Repositories tab. Stored project "
          "knowledge is kept; only the verified snapshot is refetched.",
          retryable=True),
    _stop("SOURCE_ONLY_SNAPSHOT", BLOCKED,
          "This session holds a verified source snapshot but not a full archive, "
          "so dependencies cannot be prepared and tests cannot be executed.",
          "Reconnect with a full archive import to enable runtime verification. "
          "Editing existing files and static checks remain available."),
    _stop("UNSUPPORTED_FILENAME", BLOCKED,
          "The full archive contains a path this operating system cannot create, "
          "so it was not expanded.",
          "Use the source-only workflow for static analysis and patching, or "
          "import this repository on a filesystem that accepts the path."),
    _stop("PARTIAL_SNAPSHOT", BLOCKED,
          "Only part of the repository could be read, so analysis would be "
          "incomplete and a patch could be built against missing context.",
          "Select a smaller folder inside the repository, or raise the source "
          "limits, then reconnect."),
    _stop("STALE_SOURCE", BLOCKED,
          "The indexed source no longer matches the current commit.",
          "Reindex the repository session. Editing against stale source is "
          "refused on purpose.",
          retryable=True),
    _stop("SNAPSHOT_CHANGED", BLOCKED,
          "The workspace changed while this task was running.",
          "Reconnect the repository and run the task again; no files were changed.",
          retryable=True),

    # --- retrieval -------------------------------------------------------
    _stop("RETRIEVAL_EMPTY", BLOCKED,
          "No eligible source context could be selected for this request.",
          "Name the function, class or file to change. A request with no symbol "
          "and no path cannot be grounded in this repository."),
    _stop("SYMBOL_NOT_FOUND", BLOCKED,
          "The symbol named in the request is not defined anywhere in this "
          "commit's indexed sources.",
          "Check the name against the pinned commit, reindex the session, or "
          "point the task at the file that defines it."),
    _stop("PATH_NOT_FOUND", BLOCKED,
          "The path named in the request is not present in this commit.",
          "Confirm the path against the pinned commit, or name the function "
          "instead of the file."),

    # --- model access ----------------------------------------------------
    _stop("AI_DISABLED", BLOCKED,
          "This workflow needs a configured model and none is available.",
          "Launch the dashboard with model settings configured. Analyse Code and "
          "Security Audit run offline without one."),
    _stop("AI_UNAVAILABLE", FAILED,
          "The model did not return a usable proposal.",
          "Check provider availability and billing, then run the task again.",
          retryable=True),
    _stop("APPROVAL_DECLINED", BLOCKED,
          "The request was not approved, so nothing was sent or changed.",
          "Run the task again and approve the exact payload shown if it looks "
          "correct."),
    _stop("BUDGET_EXHAUSTED", BLOCKED,
          "The approved spend or call budget for this run was used up.",
          "Start a new run to authorise a fresh budget, or narrow the task."),

    # --- editing ---------------------------------------------------------
    _stop("EDIT_ANCHOR_MISSING", FAILED,
          "The proposed edit did not match the exact shared source, so it was "
          "rejected before anything was written.",
          "Narrow the task to one function and run it again; the retry budget "
          "for this run is spent.",
          retryable=True),
    _stop("EDIT_OUT_OF_SCOPE", BLOCKED,
          "The proposed edit targeted a path outside the shared editable source.",
          "Restrict the task to files that were retrieved as context, or widen "
          "the scope explicitly."),
    _stop("PROTECTED_PATH", BLOCKED,
          "The proposed edit targeted a protected path such as a test, build or "
          "packaging file.",
          "Use Generate Tests to change test files. Packaging and configuration "
          "files are not editable by this workflow."),
    _stop("SYNTAX_UNVERIFIED", FAILED,
          "The candidate did not parse, so it was discarded without being "
          "written.",
          "Run the task again with a narrower description.",
          retryable=True),
    _stop("STAGING_DECLINED", NO_PATCH,
          "The candidate was not approved, so nothing was written.",
          "Review the diff and run the task again if the change looks correct. "
          "The original files were never modified."),
    _stop("NO_CHANGE", NO_PATCH,
          "The model proposed no change for this request.",
          "Describe the expected behaviour and the observed behaviour, or point "
          "the task at a specific function."),

    # --- runtime verification -------------------------------------------
    _stop("RUNTIME_UNAVAILABLE", CANDIDATE,
          "No eligible isolated runtime was available, so the existing test "
          "suite was not run. The candidate is staged but unproven.",
          "Install and approve the pinned container runtime to enable isolated "
          "test execution, then rerun verification on the staged candidate."),
    _stop("DEPENDENCIES_UNAVAILABLE", CANDIDATE,
          "Project dependencies could not be prepared inside the isolated "
          "runtime, so tests did not run. The candidate is staged but unproven.",
          "Check that the repository's lockfile installs offline, or approve "
          "dependency preparation for this run."),
    _stop("NO_TESTS_RUN", CANDIDATE,
          "No test suite was detected, so nothing verified this change.",
          "Use Generate Tests to create an issue-specific regression test, then "
          "verify the candidate against it."),
    _stop("TESTS_FAILED", FAILED,
          "The existing test suite failed on the candidate. This is not a repair.",
          "Review the failing output and the staged diff. The original files "
          "were never modified."),
    _stop("BASELINE_FAILED", BLOCKED,
          "The existing test suite already failed on the unmodified commit, so a "
          "pass or fail on the candidate would prove nothing.",
          "Fix or exclude the pre-existing failures, or verify against a "
          "targeted issue-specific test instead."),
    _stop("TIMEOUT", FAILED,
          "Verification exceeded its time limit and was stopped.",
          "Narrow the test selection or raise the approved time limit, then run "
          "verification again.",
          retryable=True),
    _stop("RETRY_LIMIT", FAILED,
          "The approved retry budget for this run was reached without a verified "
          "result.",
          "Review the last candidate and its evidence, then start a new run with "
          "a narrower task."),
    _stop("EVIDENCE_MISMATCH", FAILED,
          "Test evidence did not match the staged diff and source revision, so it "
          "was not accepted as proof.",
          "Rerun verification. Evidence is bound to an exact diff and commit and "
          "is never carried across runs."),

    # --- fallback --------------------------------------------------------
    _stop("INTERNAL_ERROR", FAILED,
          "The task stopped on an internal error. No repository files were "
          "changed.",
          "Check Activity & Evidence for this run, then try again.",
          retryable=True),
)}

# Retrieval gap codes map onto stop codes of the same name where one exists.
GAP_STOPS = {"SYMBOL_NOT_FOUND", "PATH_NOT_FOUND"}


def stop(code, *, detail=""):
    """Look up a stop, optionally appending run-specific detail to the reason."""
    found = STOPS.get(code) or STOPS["INTERNAL_ERROR"]
    if not detail:
        return found
    return Stop(found.code, found.state, (found.reason + " " + detail).strip(),
                found.remediation, found.retryable)


def is_progress(state):
    return state in ORDER


def advance(current, target):
    """Validate a forward transition. Terminal states are final."""
    if current in TERMINAL:
        raise ValueError("Run already finished in %s" % current)
    if target in TERMINAL:
        return target
    if target not in ORDER or current not in ORDER:
        raise ValueError("Unknown lifecycle state")
    if ORDER.index(target) < ORDER.index(current):
        raise ValueError("Lifecycle does not move backwards")
    return target


@dataclass
class Timeline:
    """The live task timeline the workflow page renders."""
    state: str = IMPORTED
    steps: list = field(default_factory=list)
    stop: Stop | None = None

    def enter(self, state, detail=""):
        self.state = advance(self.state, state)
        self.steps.append(dict(state=self.state, label=LABELS[self.state],
                               detail=detail, terminal=self.state in TERMINAL))
        return self.state

    def note(self, detail):
        self.steps.append(dict(state=self.state, label=LABELS[self.state],
                               detail=detail, terminal=False))

    def halt(self, code, *, detail=""):
        self.stop = stop(code, detail=detail)
        self.state = self.stop.state
        self.steps.append(dict(state=self.state, label=LABELS[self.state],
                               detail=self.stop.reason, terminal=True,
                               code=self.stop.code,
                               remediation=self.stop.remediation))
        return self.stop

    def as_dict(self):
        return dict(state=self.state, label=LABELS.get(self.state, self.state),
                    steps=self.steps, proven=self.state in PROVEN,
                    stop=self.stop.as_dict() if self.stop else None)
