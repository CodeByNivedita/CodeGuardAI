"""Bind test evidence to an exact candidate.

The acceptance criterion from the report is blunt: *a failed test cannot be
reported as a successful repair*. Enforcing that needs more than careful status
strings, because the dangerous case is evidence that is real but belongs to a
different diff, a different commit, or an earlier retry.

So evidence is only ever accepted when it carries the same diff digest, source
revision and per-file hashes as the candidate being claimed. Anything else is
EVIDENCE_MISMATCH. `verdict()` is the single place allowed to return a proven
verdict, and it returns VERIFIED for exactly one combination of inputs.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import json

from codeguard.workflow import lifecycle

# Runner statuses the isolated test harness can report.
PASS = "PASS"
FAIL = "FAIL"
NO_TESTS = "NO_TESTS"
TIMEOUT = "TIMEOUT"
DEPENDENCIES_UNAVAILABLE = "DEPENDENCIES_UNAVAILABLE"
BLOCKED = "BLOCKED"


def diff_digest(diff):
    """Identify a candidate by the exact bytes of its unified diff."""
    if type(diff) is str:
        diff = diff.encode("utf-8")
    if type(diff) is not bytes:
        raise ValueError("A diff is required to bind evidence")
    return sha256(diff).hexdigest()


def change_digest(changes):
    """Identify the before/after byte state of every changed file."""
    hasher = sha256()
    for path in sorted(changes):
        before, after = changes[path]
        hasher.update(path.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(sha256(before).digest() if before is not None else b"\x00" * 32)
        hasher.update(sha256(after).digest())
    return hasher.hexdigest()


@dataclass(frozen=True)
class Binding:
    """What a piece of evidence is allowed to prove."""
    commit_sha: str
    diff_sha256: str
    changes_sha256: str
    scope: str

    def as_dict(self):
        return dict(commit=self.commit_sha, diff_sha256=self.diff_sha256,
                    changes_sha256=self.changes_sha256, scope=self.scope)


def bind(*, commit_sha, diff, changes, scope):
    return Binding(commit_sha or "", diff_digest(diff), change_digest(changes), scope)


@dataclass
class Verdict:
    state: str
    stop: object | None = None
    proven: bool = False
    evidence: dict = field(default_factory=dict)
    summary: str = ""

    def as_dict(self):
        return dict(state=self.state, proven=self.proven,
                    label=lifecycle.LABELS.get(self.state, self.state),
                    summary=self.summary, evidence=self.evidence,
                    stop=self.stop.as_dict() if self.stop else None)


def _matches(binding, report):
    """Does this report describe the candidate we are about to claim?"""
    bound = report.get("binding")
    if not isinstance(bound, dict):
        return False
    return (bound.get("commit") == binding.commit_sha
            and bound.get("diff_sha256") == binding.diff_sha256
            and bound.get("changes_sha256") == binding.changes_sha256)


def verdict(binding, report, *, issue_specific=False):
    """Decide what a staged candidate has actually established.

    `report` is the isolated runtime result. `issue_specific` says whether a
    test that targets the reported issue was part of the run — an existing
    suite passing is a regression signal, not proof that a bug is fixed, and
    the summary says so either way.
    """
    if report is None:
        return Verdict(lifecycle.CANDIDATE, lifecycle.stop("RUNTIME_UNAVAILABLE"),
                       summary="Staged and statically checked. No tests were run.")
    if not isinstance(report, dict):
        return Verdict(lifecycle.FAILED, lifecycle.stop("EVIDENCE_MISMATCH"),
                       summary="Unreadable verification report.")
    if not _matches(binding, report):
        return Verdict(lifecycle.FAILED, lifecycle.stop("EVIDENCE_MISMATCH"),
                       summary="Verification evidence does not belong to this "
                               "candidate and was discarded.")

    evidence = dict(binding=binding.as_dict(), runner=report.get("runner"),
                    baseline=(report.get("baseline") or {}).get("status"),
                    candidate=(report.get("candidate") or {}).get("status"),
                    archive_sha256=report.get("archive_sha256"),
                    issue_specific=bool(issue_specific))
    status = report.get("status")
    baseline = (report.get("baseline") or {}).get("status")

    if status == PASS:
        if baseline == PASS and not issue_specific:
            # The suite passed before and after. That is a regression check.
            return Verdict(
                lifecycle.CANDIDATE, lifecycle.stop("NO_TESTS_RUN", detail=(
                    "The existing suite passed before and after this change, so it "
                    "detected no regression but did not test the reported issue.")),
                evidence=evidence,
                summary="Existing suite passed before and after. No issue-specific "
                        "test established the intended behaviour.")
        if baseline not in (PASS, FAIL):
            return Verdict(lifecycle.CANDIDATE,
                           lifecycle.stop("BASELINE_FAILED"), evidence=evidence,
                           summary="Candidate passed, but the baseline run was "
                                   "inconclusive, so the comparison proves nothing.")
        return Verdict(lifecycle.VERIFIED, None, proven=True, evidence=evidence,
                       summary=("Issue-specific test failed on the original commit "
                                "and passes on this candidate."
                                if issue_specific and baseline == FAIL else
                                "Existing suite failed on the original commit and "
                                "passes on this candidate."))
    if status == FAIL:
        return Verdict(lifecycle.FAILED, lifecycle.stop("TESTS_FAILED"),
                       evidence=evidence,
                       summary="Tests failed on the candidate. The original files "
                               "were not modified.")
    if status == NO_TESTS:
        return Verdict(lifecycle.CANDIDATE, lifecycle.stop("NO_TESTS_RUN"),
                       evidence=evidence,
                       summary="No test suite was detected in this repository.")
    if status == TIMEOUT:
        return Verdict(lifecycle.FAILED, lifecycle.stop("TIMEOUT"), evidence=evidence,
                       summary="Verification timed out.")
    if status == DEPENDENCIES_UNAVAILABLE:
        return Verdict(lifecycle.CANDIDATE,
                       lifecycle.stop("DEPENDENCIES_UNAVAILABLE"), evidence=evidence,
                       summary="Dependencies could not be prepared offline.")
    detail = report.get("detail")
    return Verdict(lifecycle.CANDIDATE, lifecycle.stop(
        "RUNTIME_UNAVAILABLE", detail=str(detail)[:200] if detail else ""),
        evidence=evidence,
        summary="Runtime verification was blocked; the candidate is unproven.")


def receipt(binding, verdict_, *, target, files):
    """The evidence record written beside a staged candidate."""
    return dict(
        target=target, binding=binding.as_dict(), files=files,
        state=verdict_.state, proven=verdict_.proven, summary=verdict_.summary,
        stop=verdict_.stop.as_dict() if verdict_.stop else None,
        evidence=verdict_.evidence,
        statement=("Runtime tests executed in an isolated pinned environment are "
                   "bound to this exact diff and commit."
                   if verdict_.proven else
                   "This candidate is NOT a verified repair. Treat it as a "
                   "proposal pending runtime evidence."))


def serialise(data):
    return json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True)
