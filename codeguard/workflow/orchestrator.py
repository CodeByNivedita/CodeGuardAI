"""The single task orchestrator.

Six development tabs and the Command Centre call this, each with a different
task type and success criterion, but none with its own copy of the repair
lifecycle. The orchestrator owns: lifecycle state, checkpointing to durable
memory, retrieval, model proposal and validation, staging, isolated
verification, evidence binding and what gets remembered afterwards.

It does not own the safety boundary. Validation, path protection, syntax
checking, staging, container pinning and approval remain with the existing
engine modules and are called through `Capabilities`, so V2 adds a workflow
without widening what the agent may do.
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from codeguard.intelligence import (Retriever, file_hashes, index_sources_cached,
                                    source_digest)
from codeguard.memory import MemoryStore, project_id
from codeguard.workflow import lifecycle, proof

READ_ONLY = ("analyse", "security")
WRITE_TASKS = ("fix", "feature", "tests", "refactor")
ALL_TASKS = READ_ONLY + WRITE_TASKS

# Success criteria per task. The lifecycle is shared; the bar is not.
CRITERIA = {
    "fix": "An issue-specific or existing test that fails before the change and "
           "passes after it.",
    "feature": "The new behaviour exercised by a test, with the existing suite "
               "still passing.",
    "tests": "A new test that runs and reports a real result against the current "
             "source.",
    "refactor": "The existing suite passing unchanged, with no behavioural diff.",
    "analyse": "A parsed structural report with coverage and omissions stated.",
    "security": "Static findings with locations and review guidance, not a "
                "completeness claim.",
}


# Validation refusals worth one corrected proposal: the model aimed at real
# shared source and missed. Anything else is a scope or safety refusal and is
# never retried.
RETRYABLE_EDITS = ("EDIT_ANCHOR_MISSING", "SYNTAX_UNVERIFIED")
RETRY_TASKS = ("fix", "feature", "refactor")


@dataclass
class Capabilities:
    """Everything the orchestrator is allowed to do, injected by the caller.

    Keeping these as callables means the workflow can be tested end to end
    without a model, a container or a network, and means the orchestrator
    cannot reach past the safety modules it is handed. Approval lives here
    too, so the two boundaries that need a human — paid model use, and writing
    a candidate — are explicit rather than buried in a call site.
    """
    propose: Callable | None = None          # (payload, attempt) -> (proposal, error)
    validate: Callable | None = None         # (task, files, packet, proposal) -> (summary, changes)
    stage: Callable | None = None            # (changes, target) -> (folder, candidate)
    verify: Callable | None = None           # (changes, emit) -> runtime report
    approve_stage: Callable = lambda diff: True   # approval before writing a candidate
    precheck: Callable = lambda changes: None     # raise if the source moved under us
    emit: Callable = lambda text: None       # progress callback
    redact: Callable = lambda text: text     # local privacy gate for outbound text
    static_scan: Callable | None = None      # (files) -> (report, candidates)
    security_scan: Callable | None = None    # (files) -> findings
    render_diff: Callable | None = None      # (changes) -> unified diff text
    retries: int = 1                         # corrected proposals allowed
    runtime_retries: int = 0                 # proposals allowed after a failed test run


@dataclass
class Session:
    """A connected repository, as every workflow sees it."""
    key: str
    kind: str                       # local | github
    label: str
    files: dict                     # {path: bytes}
    commit_sha: str = ""
    branch: str = ""
    scope: str = "local"            # archive | source-only | local
    archive: bytes | None = None
    runtime: str = "unknown"

    @property
    def target(self):
        if self.commit_sha:
            return "%s @ %s" % (self.label, self.commit_sha[:12])
        return self.label

    @property
    def can_execute(self):
        return self.scope == "archive"

    def index_key(self, digest):
        """What the code index is keyed by.

        An imported session is keyed by its pinned commit. A local workspace has
        no commit, so it is keyed by the digest of its current source: a change
        produces a different key, which is the same freshness guarantee by a
        different route.
        """
        return self.commit_sha or ("local-" + digest)


@dataclass
class Result:
    run_id: str | None = None
    task: str = ""
    target: str = ""
    timeline: dict = field(default_factory=dict)
    state: str = lifecycle.IMPORTED
    summary: str = ""
    criterion: str = ""
    retrieval: dict = field(default_factory=dict)
    sources: list = field(default_factory=list)
    findings: list = field(default_factory=list)
    coverage: list = field(default_factory=list)
    diff: str = ""
    changed: list = field(default_factory=list)
    evidence: dict = field(default_factory=dict)
    stop: dict | None = None
    proven: bool = False
    folder: str = ""
    candidate: str = ""
    memory: dict = field(default_factory=dict)
    issue: dict | None = None
    security: list = field(default_factory=list)
    truncation: str = ""
    runtime: str = "NOT RUN"
    runtime_report: dict | None = None

    def as_dict(self):
        data = dict(self.__dict__)
        return data


class Workflow:
    """Runs one task against one repository session."""

    def __init__(self, session, capabilities, *, store=None, project_root=None,
                 memory_directory=None):
        self.session = session
        self.caps = capabilities
        self.timeline = lifecycle.Timeline()
        self.store = store
        if self.store is None and project_root is not None:
            try:
                self.store = MemoryStore(Path(project_root),
                                         directory=memory_directory).migrate()
            except Exception:
                self.store = None
        identity = (session.label if session.kind == "github"
                    else str(project_root or session.label))
        self.pid = project_id(session.kind, identity)
        self.run_id = None
        self._remember(session)

    # ------------------------------------------------------------- memory

    def _remember(self, session):
        if self.store is None:
            return
        try:
            self.store.ensure_project(self.pid, session.kind, session.label)
            self.store.save_session(
                session_key=session.key, pid=self.pid, branch=session.branch,
                commit_sha=session.commit_sha, scope=session.scope,
                snapshot_sha256=source_digest(session.files),
                file_count=len(session.files),
                byte_count=sum(len(v) for v in session.files.values() if v),
                runtime=session.runtime)
        except Exception:
            # Memory is an accelerator, never a gate. A task still runs without it.
            self.store = None

    def _checkpoint(self, state, detail, payload=None):
        if self.store is None or self.run_id is None:
            return
        try:
            self.store.checkpoint(self.run_id, state, detail, payload)
        except Exception:
            pass

    def _enter(self, state, detail=""):
        self.timeline.enter(state, detail)
        if detail:
            self.caps.emit(detail)
        self._checkpoint(state, detail)
        return state

    def _halt(self, code, *, detail="", result=None):
        stop = self.timeline.halt(code, detail=detail)
        if self.store is not None and self.run_id is not None:
            try:
                self.store.finish_run(self.run_id, stop.state, stop_code=stop.code,
                                      stop_reason=stop.reason,
                                      remediation=stop.remediation)
            except Exception:
                pass
        result = result or Result()
        result.run_id = self.run_id
        result.state = stop.state
        result.stop = stop.as_dict()
        result.timeline = self.timeline.as_dict()
        result.summary = result.summary or stop.reason
        return result

    # ------------------------------------------------------------ indexing

    def index(self, *, force=False):
        """Index the session's sources, reusing memory when the key matches.

        Freshness is checked against stored content hashes, so a changed file
        is reindexed instead of being served from an earlier commit's rows.
        """
        entries, report = index_sources_cached(self.session.files)
        self.entries = entries
        self.index_key = self.session.index_key(source_digest(self.session.files))
        stale = None
        if self.store is not None:
            current = file_hashes(self.session.files)
            try:
                stale = self.store.stale_paths(self.pid, self.index_key, current)
                if force or stale["changed"] or stale["missing"]:
                    self.store.index_commit(pid=self.pid,
                                            commit_sha=self.index_key,
                                            files=entries)
                    stale = self.store.stale_paths(self.pid, self.index_key,
                                                   current)
            except Exception:
                stale = None
        report["freshness"] = stale
        self.index_report = report
        return report

    def retriever(self):
        return Retriever(self.session.files, self.entries, store=self.store,
                         pid=self.pid,
                         commit=getattr(self, "index_key", self.session.commit_sha))

    # ---------------------------------------------------------------- run

    def run(self, task, prompt="", *, issue=None, automatic=False, mode=None):
        """Execute one task through the shared lifecycle.

        An approval refusal raised by a capability propagates to the caller,
        but the durable run record is closed first so a declined task does not
        linger as resumable.
        """
        try:
            return self._run(task, prompt, issue=issue, automatic=automatic,
                             mode=mode)
        except Exception as exc:
            if self.store is not None and self.run_id is not None:
                try:
                    self.store.finish_run(self.run_id, lifecycle.BLOCKED,
                                          stop_code="APPROVAL_DECLINED",
                                          stop_reason=str(exc)[:200])
                except Exception:
                    pass
            raise

    def _run(self, task, prompt="", *, issue=None, automatic=False, mode=None):
        if task not in ALL_TASKS:
            return self._halt("INTERNAL_ERROR", detail="Unknown task type.")
        mode = mode or ("auto" if automatic else "manual")
        result = Result(task=task, target=self.session.target,
                        criterion=CRITERIA.get(task, ""),
                        issue=issue)

        if self.store is not None:
            try:
                self.run_id = self.store.start_run(
                    pid=self.pid, session_key=self.session.key, task=task, mode=mode,
                    request=prompt or (issue or {}).get("title", ""),
                    issue_number=(issue or {}).get("number"),
                    commit_sha=self.session.commit_sha, state=lifecycle.IMPORTED)
            except Exception:
                self.run_id = None
        result.run_id = self.run_id

        if not self.session.files:
            return self._halt("NO_SOURCES", result=result)

        self._enter(lifecycle.ANALYSING, "Indexing sources and checking freshness")
        report = self.index()
        if report.get("freshness") and report["freshness"].get("changed"):
            return self._halt("STALE_SOURCE", result=result, detail=(
                "%d indexed file(s) changed." % len(report["freshness"]["changed"])))
        result.memory = dict(indexed=report, persistent=self.store is not None)

        if self.caps.static_scan is not None:
            static, _ = self.caps.static_scan(self.session.files)
            result.coverage = static.get("coverage", [])
            # If the scan stopped at its own budget, say so: a silent partial
            # scan looks identical to a clean one.
            result.truncation = static.get("limit_hit", "") or ""
            result.findings = [
                {k: row[k] for k in ("path", "line", "title", "status", "detail")
                 if k in row} for row in static.get("findings", [])[:35]]
            frameworks = ", ".join(static.get("frameworks", [])) or "not identified"
        else:
            static, frameworks = {}, "not identified"

        # ---- read-only workflows finish here, with an honest scope statement.
        if task == "analyse":
            self.timeline.enter(lifecycle.REPORTED, "Static analysis complete")
            result.state = lifecycle.REPORTED
            result.summary = ("%d files parsed, %d static findings. Frameworks: %s."
                              % (static.get("scanned", 0),
                                 static.get("total_findings", 0), frameworks))
            return self._finish(result, outcome="reported",
                                evidence_kind="static_only",
                                lesson="Structure and frameworks recorded for reuse.")
        if task == "security":
            if self.caps.security_scan is not None:
                result.security = self.caps.security_scan(self.session.files)
            self.timeline.enter(lifecycle.REPORTED, "Static audit complete")
            result.state = lifecycle.REPORTED
            if result.security:
                counts = {}
                for row in result.security:
                    label = row.get("detail", "Unlabeled risk")
                    counts[label] = counts.get(label, 0) + 1
                breakdown = "; ".join(
                    "%d x %s" % (n, label.rstrip(".")) for label, n in counts.items())
                result.summary = ("%d potential risk(s) require review - %s. This is a "
                                  "static heuristic audit, not a completeness claim."
                                  % (len(result.security), breakdown))
            else:
                result.summary = ("No potential risks matched the static heuristic "
                                  "patterns. This is a static heuristic audit, not a "
                                  "completeness claim.")
            return self._finish(result, outcome="reported",
                                evidence_kind="static_only",
                                lesson="Static risk surface recorded for reuse.")

        # ---- change workflows -------------------------------------------
        self._enter(lifecycle.PLANNING, "Retrieving symbol-aware context")
        recalled = []
        if self.store is not None:
            try:
                recalled = self.store.recall(
                    self.pid, "%s %s" % (prompt, (issue or {}).get("title", "")))
            except Exception:
                recalled = []
        result.memory["recalled"] = [
            dict(summary=r["summary"], lesson=r["lesson"], outcome=r["outcome"],
                 verified=bool(r["verified"])) for r in recalled]

        packet = self.retriever().retrieve(prompt, issue, task=task)
        result.retrieval = dict(
            tiers=packet.tiers, expanded=packet.expanded,
            references=packet.references,
            gaps=[dict(code=g.code, detail=g.detail, expansion=g.expansion)
                  for g in packet.gaps])
        result.sources = [dict(path=r["path"], line=r["start_line"],
                               end=r["end_line"], tier=r["tier"],
                               symbol=r["symbol"], why=r["why"],
                               is_test=r["is_test"]) for r in packet.rows]
        self._checkpoint(lifecycle.PLANNING, "Context selected",
                         dict(paths=[r["path"] for r in packet.rows][:12],
                              tiers=packet.tiers))

        if not packet.rows:
            blocking = [g for g in packet.gaps if g.code in lifecycle.GAP_STOPS]
            if blocking:
                return self._halt(blocking[0].code, result=result,
                                  detail=blocking[0].expansion)
            return self._halt("RETRIEVAL_EMPTY", result=result)

        if self.caps.propose is None:
            return self._halt("AI_DISABLED", result=result)

        # The packet stays unnumbered: validation compares it byte for byte
        # against the real file. The provider gets a numbered copy, because the
        # model is instructed to answer with displayed inclusive line numbers
        # and cannot do that against source with no numbers on it.
        sources = packet.as_sources()
        payload = dict(task=task, frameworks=static.get("frameworks", []),
                       request=self.caps.redact(prompt)[:1400],
                       issue=({"title": self.caps.redact(issue.get("title", ""))[:300],
                               "body": self.caps.redact(issue.get("body", ""))[:1600]}
                              if issue else None),
                       success_criterion=CRITERIA.get(task, ""),
                       sources=numbered(sources))
        if result.memory["recalled"]:
            # Prior verified lessons only. An unverified guess is never offered
            # to the model as if it were established.
            payload["prior_verified_lessons"] = [
                r["lesson"] for r in result.memory["recalled"] if r["verified"]][:3]

        self._enter(lifecycle.EDITING, "Requesting a bounded patch proposal")
        payload, dropped = fit_payload(payload)
        if dropped:
            self.timeline.note("Context trimmed to %d source(s) to fit the provider "
                               "request limit." % len(payload["sources"]))
            sources = sources[:len(payload["sources"])]
        outcome_ = self._propose_and_verify(task, payload, sources, issue, result,
                                            automatic)
        if isinstance(outcome_, Result):
            return outcome_
        summary, changes, diff, binding, decision, report = outcome_

        result.summary = summary or ""
        result.diff = diff
        result.changed = sorted(changes)
        result.evidence = decision.evidence
        result.proven = decision.proven
        if report is not None:
            result.runtime_report = report
            result.runtime = str(report.get("status") or "NOT RUN")

        # ---- staging -------------------------------------------------------
        if not automatic and not self.caps.approve_stage(diff):
            return self._halt("STAGING_DECLINED", result=result)
        try:
            self.caps.precheck(changes)
        except Exception as exc:
            return self._halt("SNAPSHOT_CHANGED", result=result,
                              detail=str(exc)[:160])
        if self.caps.stage is not None:
            folder, candidate = self.caps.stage(changes, self.session.target)
            result.folder, result.candidate = folder, candidate
            try:
                (Path(folder) / "evidence.json").write_text(
                    proof.serialise(proof.receipt(
                        binding, decision, target=self.session.target,
                        files=result.changed)), encoding="utf-8")
            except OSError:
                pass

        self.timeline.enter(decision.state, decision.summary)
        result.state = decision.state
        result.summary = (result.summary + " " + decision.summary).strip()
        if decision.stop is not None:
            result.stop = decision.stop.as_dict()
        result.timeline = self.timeline.as_dict()
        outcome = {lifecycle.VERIFIED: "verified", lifecycle.FAILED: "failed",
                   lifecycle.CANDIDATE: "blocked"}.get(decision.state, "blocked")
        evidence_kind = ("runtime_tests" if decision.proven else
                         "static_only" if changes else "none")
        return self._finish(result, outcome=outcome, evidence_kind=evidence_kind,
                            lesson=_lesson(task, decision, result))

    # ------------------------------------------------ propose, retry, verify

    def _propose_and_verify(self, task, payload, sources, issue, result, automatic):
        """Run the bounded propose → validate → test cycle.

        A corrected proposal is requested only when the refusal says the model
        aimed at real shared source and missed its anchor, and only within the
        approved retry budget. A refusal about scope, protection or read-only
        tasks is final: retrying it would be asking the model to try again at
        something it is not allowed to do.
        """
        attempts = 1 + max(0, int(self.caps.retries))
        runtime_budget = max(0, int(self.caps.runtime_retries)) if automatic else 0
        last_good = None

        for attempt in range(attempts + runtime_budget):
            proposal, error = self.caps.propose(payload, attempt)
            if error is not None or proposal is None:
                if last_good is not None:
                    self.timeline.note("Retry unavailable; keeping the earlier "
                                       "unverified candidate.")
                    return last_good
                # Errors may arrive as "code: cause"; branch on the code.
                word = str(error).split(":", 1)[0].strip()
                # budget_exhausted is a LOCAL limit, never the provider's
                # answer, so it must not send the user off to check billing.
                code = ("BUDGET_EXHAUSTED" if word == "budget_exhausted"
                        else "AI_UNAVAILABLE")
                return self._halt(code, result=result,
                                  detail=str(error)[:120] if error else "")

            try:
                summary, changes = self.caps.validate(
                    task, self.session.files, sources, proposal)
            except Exception as exc:
                code = _edit_stop(exc)
                can_retry = (attempt < attempts - 1 and code in RETRYABLE_EDITS
                             and task in RETRY_TASKS)
                if not can_retry:
                    if last_good is not None:
                        self.timeline.note("Retry rejected; keeping the earlier "
                                           "unverified candidate.")
                        return last_good
                    raise
                self.timeline.note("Candidate rejected: %s Requesting one "
                                   "corrected proposal." % str(exc)[:160])
                self._checkpoint(lifecycle.EDITING, "Validation refused",
                                 dict(code=code, attempt=attempt))
                payload = dict(payload, validation_feedback=(
                    str(exc)[:300] + " Use an existing shared path and an exact "
                    "numbered line range. Do not guess unavailable source."))
                continue

            if not changes:
                if last_good is not None:
                    return last_good
                return self._halt("NO_CHANGE", result=result)

            diff = self.caps.render_diff(changes) if self.caps.render_diff else ""
            binding = proof.bind(commit_sha=self.session.commit_sha, diff=diff,
                                 changes=changes, scope=self.session.scope)

            # Whether verification is possible is the capability's call: an
            # automatic run can fetch the pinned archive itself, while a
            # session with no runtime supplies no verify at all.
            report_ = None
            if self.caps.verify is not None:
                self._enter(lifecycle.TESTING,
                            "Running isolated baseline and candidate tests")
                report_ = self.caps.verify(changes, self.caps.emit)
                if isinstance(report_, dict):
                    report_.setdefault("binding", binding.as_dict())
            elif not self.session.can_execute:
                self.timeline.note("Source-only session: no isolated runtime "
                                   "available")

            decision = proof.verdict(
                binding, report_,
                issue_specific=bool((issue or {}).get("number") and task == "tests"))
            last_good = (summary, changes, diff, binding, decision, report_)

            # A failed suite inside an approved automatic run may be answered
            # with one corrected patch; the failure output is filtered first.
            if (decision.state == lifecycle.FAILED and runtime_budget > 0
                    and attempt < attempts + runtime_budget - 1):
                runtime_budget -= 1
                output = ((report_ or {}).get("candidate") or {}).get("output", "")
                self.timeline.note("Runtime tests failed; requesting a corrected "
                                   "patch within the approved scope.")
                payload = dict(payload,
                               validation_feedback="The prior candidate failed the "
                               "existing runtime tests. Revise the original patch.",
                               runtime_feedback=redact_output(output),
                               prior_patch=diff[:1000])
                continue
            return last_good

        if last_good is not None:
            return last_good
        return self._halt("RETRY_LIMIT", result=result)

    # ----------------------------------------------------------- finishing

    def _finish(self, result, *, outcome, evidence_kind, lesson):
        result.timeline = self.timeline.as_dict()
        result.run_id = self.run_id
        if self.store is not None and self.run_id is not None:
            try:
                self.store.finish_run(self.run_id, result.state,
                                      stop_code=(result.stop or {}).get("code"),
                                      stop_reason=(result.stop or {}).get("reason"),
                                      remediation=(result.stop or {}).get(
                                          "remediation"))
                self.store.record_experience(
                    pid=self.pid, run_id=self.run_id, task=result.task,
                    summary=result.summary[:600], lesson=lesson,
                    outcome=outcome, evidence_kind=evidence_kind,
                    verified=result.proven, commit_sha=self.session.commit_sha,
                    paths=result.changed or [s["path"] for s in result.sources])
            except Exception:
                pass
        return result


# The planner refuses a request body over this size, so trim here where the
# reason can be explained rather than letting it fail as "invalid_response".
PAYLOAD_LIMIT = 9000


def numbered(rows):
    """Prefix each shared line with its real file line number, as V1 did.

    The provider prompt tells the model to answer with displayed inclusive line
    numbers. Sending source without them meant every numbered edit was a guess,
    so anchors failed validation.
    """
    out = []
    for row in rows:
        lines = row["source"].split("\n")
        out.append(dict(path=row["path"], line=row["line"],
                        source="\n".join("%d: %s" % (number, text) for number, text
                                         in enumerate(lines, row["line"]))))
    return out


def fit_payload(payload, limit=PAYLOAD_LIMIT):
    """Drop the weakest sources until the request fits. Returns (payload, dropped)."""
    import json as _json

    def size(data):
        return len(_json.dumps(data, ensure_ascii=False).encode())

    sources = list(payload.get("sources") or ())
    dropped = 0
    while sources and size(dict(payload, sources=sources)) > limit:
        sources.pop()
        dropped += 1
    return dict(payload, sources=sources), dropped


def redact_output(text):
    """Test failure output may be sent back to the model, so redact it first."""
    from codeguard.memory import redaction
    return redaction.withhold_lines(str(text or ""))[-700:]


def _edit_stop(exc):
    """Map a validation refusal to its stop code without leaking internals."""
    text = str(exc)
    if text.startswith(("Exact old", "Edit anchor", "Line edit")):
        return "EDIT_ANCHOR_MISSING"
    if text.startswith("Candidate syntax"):
        return "SYNTAX_UNVERIFIED"
    if text.startswith(("Protected", "New path")):
        return "PROTECTED_PATH"
    if text.startswith(("Edit path", "Read-only")):
        return "EDIT_OUT_OF_SCOPE"
    return "INTERNAL_ERROR"


def _lesson(task, decision, result):
    """A short, reusable fact — never a claim the evidence does not support."""
    paths = ", ".join(result.changed[:3]) or "no files"
    if decision.proven:
        return "%s in %s verified by runtime tests bound to this diff." % (task, paths)
    code = (decision.stop.code if decision.stop else "UNKNOWN")
    return "%s in %s stopped at %s; candidate unproven." % (task, paths, code)
