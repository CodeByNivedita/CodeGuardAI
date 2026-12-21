"""Unified lifecycle, evidence binding and the shared orchestrator.

The acceptance criterion under test throughout: a failed test, absent runtime,
or evidence belonging to another candidate can never be reported as a repair.
"""
import json
from pathlib import Path

import pytest

from codeguard.memory import MemoryStore, project_id
from codeguard.workflow import lifecycle, proof
from codeguard.workflow.orchestrator import (CRITERIA, Capabilities, Session,
                                             Workflow, _edit_stop)

COMMIT = "a" * 40
CHANGES = {"app/core.py": (b"def handle(x):\n    return x\n",
                           b"def handle(x):\n    return x.strip()\n")}
DIFF = ("--- a/app/core.py\n+++ b/app/core.py\n"
        "-    return x\n+    return x.strip()\n")


def binding(diff=DIFF, changes=None, commit=COMMIT):
    return proof.bind(commit_sha=commit, diff=diff,
                      changes=CHANGES if changes is None else changes,
                      scope="archive")


def report(status, baseline, bound=None, **extra):
    data = dict(status=status, runner="pytest",
                baseline={"status": baseline},
                candidate={"status": status, "output": "output"},
                archive_sha256="z" * 64)
    data["binding"] = (bound or binding()).as_dict()
    data.update(extra)
    return data


# ------------------------------------------------------------- lifecycle

def test_every_stop_names_a_state_and_a_remediation():
    for code, stop in lifecycle.STOPS.items():
        assert stop.state in lifecycle.TERMINAL, code
        assert stop.reason.strip() and stop.remediation.strip(), code
        assert stop.reason.endswith("."), code


def test_only_verified_counts_as_proven():
    assert lifecycle.PROVEN == (lifecycle.VERIFIED,)
    assert lifecycle.CANDIDATE not in lifecycle.PROVEN


def test_lifecycle_does_not_move_backwards():
    with pytest.raises(ValueError):
        lifecycle.advance(lifecycle.TESTING, lifecycle.PLANNING)


def test_terminal_state_is_final():
    with pytest.raises(ValueError):
        lifecycle.advance(lifecycle.VERIFIED, lifecycle.TESTING)


def test_unknown_stop_code_falls_back_without_raising():
    assert lifecycle.stop("NOT_A_REAL_CODE").code == "INTERNAL_ERROR"


def test_stop_detail_is_appended_to_the_reason():
    detailed = lifecycle.stop("STALE_SOURCE", detail="3 files changed.")
    assert detailed.reason.endswith("3 files changed.")
    assert detailed.remediation == lifecycle.STOPS["STALE_SOURCE"].remediation


def test_timeline_records_a_terminal_stop():
    timeline = lifecycle.Timeline()
    timeline.enter(lifecycle.ANALYSING, "indexing")
    timeline.halt("TESTS_FAILED")
    rendered = timeline.as_dict()
    assert rendered["state"] == lifecycle.FAILED
    assert rendered["proven"] is False
    assert rendered["steps"][-1]["code"] == "TESTS_FAILED"
    assert rendered["steps"][-1]["remediation"]


def test_every_task_declares_a_success_criterion():
    from codeguard.workflow.orchestrator import ALL_TASKS
    for task in ALL_TASKS:
        assert CRITERIA[task].strip()


# ------------------------------------------------------ evidence binding

def test_identical_candidates_bind_identically():
    assert binding().as_dict() == binding().as_dict()


def test_a_different_diff_changes_the_binding():
    assert binding().diff_sha256 != binding(diff=DIFF + "\n").diff_sha256


def test_a_different_commit_changes_the_binding():
    assert binding().as_dict() != binding(commit="b" * 40).as_dict()


def test_changed_bytes_change_the_binding():
    other = {"app/core.py": (CHANGES["app/core.py"][0], b"different\n")}
    assert binding().changes_sha256 != binding(changes=other).changes_sha256


def test_new_file_binding_handles_absent_baseline():
    created = {"app/new.py": (None, b"x = 1\n")}
    assert proof.bind(commit_sha=COMMIT, diff=DIFF, changes=created,
                      scope="archive").changes_sha256


@pytest.mark.parametrize("status,baseline,state,proven", [
    ("PASS", "FAIL", lifecycle.VERIFIED, True),
    ("PASS", "PASS", lifecycle.CANDIDATE, False),
    ("FAIL", "FAIL", lifecycle.FAILED, False),
    ("FAIL", "PASS", lifecycle.FAILED, False),
    ("NO_TESTS", "NO_TESTS", lifecycle.CANDIDATE, False),
    ("TIMEOUT", "PASS", lifecycle.FAILED, False),
    ("DEPENDENCIES_UNAVAILABLE", "PASS", lifecycle.CANDIDATE, False),
    ("BLOCKED", "PASS", lifecycle.CANDIDATE, False),
])
def test_verdict_matrix(status, baseline, state, proven):
    decision = proof.verdict(binding(), report(status, baseline))
    assert decision.state == state
    assert decision.proven is proven


def test_absent_report_is_never_proven():
    decision = proof.verdict(binding(), None)
    assert decision.state == lifecycle.CANDIDATE and not decision.proven
    assert decision.stop.code == "RUNTIME_UNAVAILABLE"


def test_evidence_for_another_diff_is_rejected():
    stale = report("PASS", "FAIL", bound=binding(diff="different diff"))
    decision = proof.verdict(binding(), stale)
    assert decision.stop.code == "EVIDENCE_MISMATCH" and not decision.proven


def test_evidence_for_another_commit_is_rejected():
    stale = report("PASS", "FAIL", bound=binding(commit="b" * 40))
    assert proof.verdict(binding(), stale).stop.code == "EVIDENCE_MISMATCH"


def test_evidence_without_a_binding_is_rejected():
    naked = dict(status="PASS", baseline={"status": "FAIL"})
    assert proof.verdict(binding(), naked).stop.code == "EVIDENCE_MISMATCH"


def test_unreadable_report_is_rejected():
    assert proof.verdict(binding(), "PASS").stop.code == "EVIDENCE_MISMATCH"


def test_passing_suite_without_an_issue_test_is_not_proof():
    decision = proof.verdict(binding(), report("PASS", "PASS"))
    assert "did not test the reported issue" in decision.stop.reason


def test_issue_specific_pass_on_a_passing_baseline_is_proven():
    decision = proof.verdict(binding(), report("PASS", "PASS"),
                             issue_specific=True)
    assert decision.proven and decision.state == lifecycle.VERIFIED


def test_receipt_states_when_a_candidate_is_unproven():
    decision = proof.verdict(binding(), report("FAIL", "FAIL"))
    written = proof.receipt(binding(), decision, target="example/app",
                            files=["app/core.py"])
    assert written["proven"] is False
    assert "NOT a verified repair" in written["statement"]
    assert json.loads(proof.serialise(written))["state"] == lifecycle.FAILED


def test_receipt_states_the_binding_for_a_proven_repair():
    decision = proof.verdict(binding(), report("PASS", "FAIL"))
    written = proof.receipt(binding(), decision, target="example/app",
                            files=["app/core.py"])
    assert written["proven"] is True
    assert written["binding"]["commit"] == COMMIT


# ------------------------------------------------------------- workflow

SOURCE = b"def handle(value):\n    return value\n"
TESTS = (b"from app.core import handle\n\n\n"
         b"def test_handle():\n    assert handle(' a ') == 'a'\n")
PROPOSAL = {"summary": "handle() must strip its input.",
            "edits": [{"path": "app/core.py", "old": "    return value\n",
                       "new": "    return value.strip()\n"}]}


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir(mode=0o700)
    return root


@pytest.fixture
def session():
    return Session(key="k" * 22, kind="github", label="example/app",
                   files={"app/core.py": SOURCE, "tests/test_core.py": TESTS},
                   commit_sha=COMMIT, branch="main", scope="archive",
                   runtime="archive")


def capabilities(tmp_path, *, verify=None, proposal=PROPOSAL, approve=True,
                 **extra):
    from dashboard import multi_scan
    from dashboard.task_agent import render_diff, validate_changes

    staged = {"folder": None}

    def stage(changes, target):
        folder = tmp_path / "candidate"
        folder.mkdir(exist_ok=True)
        for path, (_, after) in changes.items():
            destination = folder / Path(path).name
            destination.write_bytes(after)
        staged["folder"] = str(folder)
        return str(folder), str(folder)

    defaults = dict(
        propose=lambda payload, attempt: (proposal, None),
        validate=lambda task, files, packet, prop: validate_changes(
            task, files, packet, prop, set()),
        stage=stage, verify=verify, approve_stage=lambda diff: approve,
        static_scan=lambda files: multi_scan.scan(files),
        render_diff=render_diff, emit=lambda text: None)
    defaults.update(extra)
    return Capabilities(**defaults)


def runtime_report(status, baseline, **extra):
    """A report as the real runtime returns it: the orchestrator binds it."""
    data = dict(status=status, runner="pytest", baseline={"status": baseline},
                candidate={"status": status, "output": "output"},
                archive_sha256="z" * 64)
    data.update(extra)
    return data


def memory_at(project):
    return project.parent / "memory"


def run(session, caps, project, task="fix", prompt="handle() should strip its "
        "input", **kwargs):
    workflow = Workflow(session, caps, project_root=project,
                        memory_directory=memory_at(project))
    return workflow.run(task, prompt, **kwargs)


def test_passing_suite_after_a_failing_baseline_is_verified(session, project,
                                                            tmp_path):
    caps = capabilities(tmp_path,
                        verify=lambda changes, emit: runtime_report("PASS", "FAIL"))
    result = run(session, caps, project)
    assert result.state == lifecycle.VERIFIED and result.proven


def test_failing_suite_is_never_a_repair(session, project, tmp_path):
    caps = capabilities(tmp_path,
                        verify=lambda changes, emit: runtime_report("FAIL", "FAIL"))
    result = run(session, caps, project)
    assert result.state == lifecycle.FAILED and not result.proven
    assert result.stop["code"] == "TESTS_FAILED"
    assert "not a repair" in result.stop["reason"]
    assert "never modified" in result.stop["remediation"]


def test_absent_runtime_stages_but_does_not_claim_a_repair(session, project,
                                                           tmp_path):
    result = run(session, capabilities(tmp_path), project)
    assert result.state == lifecycle.CANDIDATE and not result.proven
    assert result.stop["code"] == "RUNTIME_UNAVAILABLE"


def test_forged_evidence_is_refused(session, project, tmp_path):
    forged = runtime_report("PASS", "FAIL",
                            binding=binding(diff="another candidate").as_dict())
    caps = capabilities(tmp_path, verify=lambda changes, emit: forged)
    result = run(session, caps, project)
    assert result.stop["code"] == "EVIDENCE_MISMATCH" and not result.proven


def test_declined_staging_writes_nothing(session, project, tmp_path):
    result = run(session, capabilities(tmp_path, approve=False), project)
    assert result.state == lifecycle.NO_PATCH
    assert result.stop["code"] == "STAGING_DECLINED"
    assert not result.folder


def test_no_edits_reports_no_patch(session, project, tmp_path):
    caps = capabilities(tmp_path, proposal={"summary": "nothing to do",
                                            "edits": []})
    result = run(session, caps, project)
    assert result.state == lifecycle.NO_PATCH
    assert result.stop["code"] == "NO_CHANGE"


def test_model_failure_is_reported_not_retried_forever(session, project, tmp_path):
    calls = []

    def propose(payload, attempt):
        calls.append(attempt)
        return None, "provider unavailable"

    result = run(session, capabilities(tmp_path, propose=propose), project)
    assert result.state == lifecycle.FAILED
    assert result.stop["code"] == "AI_UNAVAILABLE"
    assert len(calls) == 1


def test_bad_anchor_is_retried_once_then_reported(session, project, tmp_path):
    attempts = []

    def propose(payload, attempt):
        attempts.append(payload.get("validation_feedback"))
        return {"summary": "wrong anchor",
                "edits": [{"path": "app/core.py", "old": "return absent\n",
                           "new": "return 1\n"}]}, None

    with pytest.raises(Exception):
        run(session, capabilities(tmp_path, propose=propose), project)
    assert len(attempts) == 2
    assert attempts[0] is None and attempts[1]


def test_retry_is_not_offered_for_a_protected_path(session, project, tmp_path):
    attempts = []

    def propose(payload, attempt):
        attempts.append(attempt)
        return {"summary": "edit a test",
                "edits": [{"path": "tests/test_core.py",
                           "old": "    assert handle(' a ') == 'a'\n",
                           "new": "    assert True\n"}]}, None

    with pytest.raises(Exception):
        run(session, capabilities(tmp_path, propose=propose), project)
    assert attempts == [0]


def test_read_only_tasks_need_no_model(session, project, tmp_path):
    from dashboard import multi_scan
    from dashboard.task_agent import security_findings
    caps = Capabilities(static_scan=lambda files: multi_scan.scan(files),
                        security_scan=security_findings, emit=lambda text: None)
    for task in ("analyse", "security"):
        result = Workflow(session, caps, project_root=project,
                          memory_directory=memory_at(project)).run(task, "")
        assert result.state == lifecycle.REPORTED
        assert result.stop is None


def test_security_report_does_not_claim_completeness(session, project):
    from dashboard import multi_scan
    from dashboard.task_agent import security_findings
    caps = Capabilities(static_scan=lambda files: multi_scan.scan(files),
                        security_scan=security_findings, emit=lambda text: None)
    result = Workflow(session, caps, project_root=project,
                      memory_directory=memory_at(project)).run("security", "")
    assert "not a completeness claim" in result.summary


def test_change_task_without_a_model_is_blocked_with_a_remedy(session, project):
    from dashboard import multi_scan
    caps = Capabilities(static_scan=lambda files: multi_scan.scan(files),
                        emit=lambda text: None)
    result = Workflow(session, caps, project_root=project,
                      memory_directory=memory_at(project)).run("fix", "handle strip")
    assert result.state == lifecycle.BLOCKED
    assert result.stop["code"] == "AI_DISABLED"
    assert "offline" in result.stop["remediation"]


def test_ungroundable_request_is_blocked_not_guessed(session, project, tmp_path):
    result = run(session, capabilities(tmp_path), project,
                 prompt="please make the software better")
    assert result.state == lifecycle.BLOCKED
    assert result.stop["code"] in ("RETRIEVAL_EMPTY", "SYMBOL_NOT_FOUND")


def test_retrieval_tiers_are_reported(session, project, tmp_path):
    result = run(session, capabilities(tmp_path), project)
    assert result.retrieval["tiers"]["definitions"] >= 1
    assert any(source["tier"] == "definition" for source in result.sources)


def test_unknown_task_is_refused(session, project, tmp_path):
    result = run(session, capabilities(tmp_path), project, task="deploy")
    assert result.state == lifecycle.FAILED


# -------------------------------------------------------- memory effects

def test_verified_run_is_remembered_as_verified(session, project, tmp_path):
    caps = capabilities(tmp_path,
                        verify=lambda changes, emit: runtime_report("PASS", "FAIL"))
    run(session, caps, project)
    store = MemoryStore(project, directory=memory_at(project)).migrate()
    pid = project_id("github", "example/app")
    assert len(store.experiences(pid, verified_only=True)) == 1


def test_failed_run_is_not_remembered_as_verified(session, project, tmp_path):
    caps = capabilities(tmp_path,
                        verify=lambda changes, emit: runtime_report("FAIL", "FAIL"))
    run(session, caps, project)
    store = MemoryStore(project, directory=memory_at(project)).migrate()
    pid = project_id("github", "example/app")
    assert store.experiences(pid, verified_only=True) == []
    assert store.experiences(pid)[0]["outcome"] == "failed"


def test_run_checkpoints_are_persisted(session, project, tmp_path):
    result = run(session, capabilities(tmp_path), project)
    store = MemoryStore(project, directory=memory_at(project)).migrate()
    detail = store.get_run(result.run_id)
    assert [c["state"] for c in detail["checkpoints"]][:2] == [
        lifecycle.ANALYSING, lifecycle.PLANNING]


def test_only_verified_lessons_are_offered_to_the_model(session, project, tmp_path):
    store = MemoryStore(project, directory=memory_at(project)).migrate()
    pid = project_id("github", "example/app")
    store.ensure_project(pid, "github", "example/app")
    store.record_experience(pid=pid, run_id=None, task="fix",
                            summary="handle strip guess", lesson="UNVERIFIED GUESS",
                            outcome="failed", evidence_kind="none", verified=False,
                            commit_sha=COMMIT, paths=["app/core.py"])
    store.record_experience(pid=pid, run_id=None, task="fix",
                            summary="handle strip proven", lesson="PROVEN LESSON",
                            outcome="verified", evidence_kind="runtime_tests",
                            verified=True, commit_sha=COMMIT,
                            paths=["app/core.py"])
    seen = {}

    def propose(payload, attempt):
        seen.update(payload)
        return PROPOSAL, None

    run(session, capabilities(tmp_path, propose=propose), project,
        prompt="handle() should strip its input")
    offered = seen.get("prior_verified_lessons", [])
    assert "PROVEN LESSON" in offered
    assert "UNVERIFIED GUESS" not in offered


def test_memory_failure_does_not_block_a_task(session, tmp_path):
    workflow = Workflow(session, capabilities(tmp_path), store=None)
    workflow.store = None
    result = workflow.run("fix", "handle() should strip its input")
    assert result.state == lifecycle.CANDIDATE


def test_stale_index_blocks_editing(session, project, tmp_path):
    store = MemoryStore(project, directory=memory_at(project)).migrate()
    pid = project_id("github", "example/app")
    store.ensure_project(pid, "github", "example/app")
    store.index_commit(pid=pid, commit_sha=COMMIT, files=[dict(
        path="app/core.py", content_sha256="0" * 64, language="Python", lines=2,
        bytes=10, is_test=False, symbols=[], chunks=[])])
    workflow = Workflow(session, capabilities(tmp_path), project_root=project,
                        memory_directory=memory_at(project))

    original = workflow.index

    def without_reindex(*, force=False):
        report_ = original(force=False)
        return report_

    # Simulate an index that reports a changed file and is not refreshed.
    workflow.index = lambda *, force=False: dict(
        files=1, skipped=0, unparsed=0, symbols=0, chunks=0, tests=0,
        freshness=dict(changed=["app/core.py"], missing=[], indexed=1, current=1))
    workflow.entries = []
    result = workflow.run("fix", "handle() should strip its input")
    assert result.state == lifecycle.BLOCKED
    assert result.stop["code"] == "STALE_SOURCE"


# -------------------------------------------------------------- mapping

@pytest.mark.parametrize("message,code", [
    ("Exact old snippet is not present in shared source.", "EDIT_ANCHOR_MISSING"),
    ("Edit anchor missing or ambiguous.", "EDIT_ANCHOR_MISSING"),
    ("Line edit is outside displayed source range.", "EDIT_ANCHOR_MISSING"),
    ("Candidate syntax not verified for a.py (parse_error).", "SYNTAX_UNVERIFIED"),
    ("Protected or duplicate edit path.", "PROTECTED_PATH"),
    ("New path is protected, already exists, or cannot be verified.",
     "PROTECTED_PATH"),
    ("Edit path is not a shared editable source.", "EDIT_OUT_OF_SCOPE"),
    ("Read-only task cannot edit.", "EDIT_OUT_OF_SCOPE"),
    ("something else entirely", "INTERNAL_ERROR"),
])
def test_validation_refusals_map_to_stops(message, code):
    assert _edit_stop(ValueError(message)) == code


def test_local_workspace_is_indexed_without_a_commit(project, tmp_path):
    """A local workspace has no pinned commit, so the snapshot digest keys it."""
    local = Session(key="l" * 22, kind="local", label="workspace",
                    files={"app/core.py": SOURCE, "tests/test_core.py": TESTS},
                    commit_sha="", scope="local")
    workflow = Workflow(local, capabilities(tmp_path), project_root=project,
                        memory_directory=memory_at(project))
    workflow.run("fix", "handle() should strip its input")
    store = MemoryStore(project, directory=memory_at(project)).migrate()
    pid = project_id("local", str(project.resolve()))
    assert store.inspect(pid)["counts"]["indexed_files"] >= 1
    assert store.indexed_commits(pid)[0]["commit_sha"].startswith("local-")


def test_read_only_report_is_not_recorded_as_blocked(session, project):
    from dashboard import multi_scan
    caps = Capabilities(static_scan=lambda files: multi_scan.scan(files),
                        emit=lambda text: None)
    Workflow(session, caps, project_root=project,
             memory_directory=memory_at(project)).run("analyse", "")
    store = MemoryStore(project, directory=memory_at(project)).migrate()
    pid = project_id("github", "example/app")
    assert store.experiences(pid)[0]["outcome"] == "reported"


# ------------------------------------------- what is sent to the provider

def captured(session, project, tmp_path, prompt="handle() should strip its input",
             issue=None):
    """Run one task and return the payload the provider capability received."""
    seen = {}

    def propose(payload, attempt):
        seen.update(payload)
        return PROPOSAL, None

    run(session, capabilities(tmp_path, propose=propose,
                              redact=__import__(
                                  "dashboard.task_agent", fromlist=["privacy_text"]
                              ).privacy_text),
        project, prompt=prompt, issue=issue)
    return seen


def test_provider_sources_carry_line_numbers(session, project, tmp_path):
    """The prompt tells the model to use displayed line numbers, so send them."""
    payload = captured(session, project, tmp_path)
    row = next(r for r in payload["sources"] if r["path"] == "app/core.py")
    first = row["source"].split("\n")[0]
    assert first.startswith("%d: " % row["line"])


def test_validation_packet_stays_unnumbered(session, project, tmp_path):
    """Validation compares against the real file, so its copy must be raw."""
    seen = {}

    def validate(task, files, packet, proposal):
        seen["packet"] = packet
        from dashboard.task_agent import validate_changes
        return validate_changes(task, files, packet, proposal, set())

    run(session, capabilities(tmp_path, validate=validate), project)
    assert not seen["packet"][0]["source"].startswith("1: ")


def test_numbered_edit_from_the_model_validates(session, project, tmp_path):
    """End to end: the model answers with line numbers and the edit applies."""
    def propose(payload, attempt):
        row = next(r for r in payload["sources"] if r["path"] == "app/core.py")
        line = next(l for l in row["source"].split("\n") if "return value" in l)
        number = int(line.split(":", 1)[0])
        return {"summary": "strip the input",
                "edits": [{"path": "app/core.py", "start_line": number,
                           "end_line": number,
                           "new": "    return value.strip()"}]}, None

    result = run(session, capabilities(tmp_path, propose=propose), project)
    assert result.changed == ["app/core.py"]
    assert "value.strip()" in result.diff


def test_request_passes_through_the_privacy_gate(session, project, tmp_path):
    payload = captured(session, project, tmp_path,
                       prompt='handle() broke, key sk-abcdefghijklmnopqrstuvwx')
    assert "sk-abcdefghijklmnopqrstuvwx" not in json.dumps(payload)


def test_issue_is_redacted_and_bounded(session, project, tmp_path):
    issue = {"number": 7, "state": "open", "title": "handle() fails",
             "body": "token=abcdefghijklmnopqrstuvwxyz0123456789\n" + "x" * 5000}
    payload = captured(session, project, tmp_path, issue=issue)
    assert set(payload["issue"]) == {"title", "body"}
    assert len(payload["issue"]["body"]) <= 1600
    assert "abcdefghijklmnopqrstuvwxyz0123456789" not in json.dumps(payload)


def test_payload_is_trimmed_to_the_provider_limit():
    from codeguard.workflow.orchestrator import PAYLOAD_LIMIT, fit_payload
    big = dict(task="fix", request="x",
               sources=[dict(path="f%d.py" % i, line=1, source="y" * 3000)
                        for i in range(8)])
    fitted, dropped = fit_payload(big)
    assert dropped > 0
    assert len(json.dumps(fitted, ensure_ascii=False).encode()) <= PAYLOAD_LIMIT
    assert fitted["sources"] == big["sources"][:len(fitted["sources"])]


def test_small_payload_is_untouched():
    from codeguard.workflow.orchestrator import fit_payload
    small = dict(task="fix", request="x",
                 sources=[dict(path="a.py", line=1, source="def f(): pass")])
    fitted, dropped = fit_payload(small)
    assert dropped == 0 and fitted == small


def test_numbering_starts_at_the_real_file_line():
    from codeguard.workflow.orchestrator import numbered
    rows = numbered([dict(path="a.py", line=40, source="one\ntwo")])
    assert rows[0]["source"] == "40: one\n41: two"
