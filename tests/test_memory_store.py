"""Durable agent memory: isolation, freshness, privacy and user control."""
import json
import os
import sqlite3
from pathlib import Path

import pytest

from codeguard.memory import MemoryStore, MemoryError_, project_id
from codeguard.memory import redaction
from codeguard.memory.vectors import DIMENSIONS, VectorIndex, cosine, embed, pack, unpack

COMMIT = "a" * 40
OTHER = "b" * 40


@pytest.fixture
def store(tmp_path):
    project = tmp_path / "project"
    project.mkdir(mode=0o700)
    return MemoryStore(project, directory=tmp_path / "private" / "store").migrate()


@pytest.fixture
def project(store):
    pid = project_id("github", "example/app")
    store.ensure_project(pid, "github", "example/app")
    return pid


def index_rows(path="app/core.py", symbol="handle", digest="c" * 64, terms=("handle",)):
    return [dict(path=path, content_sha256=digest, language="Python", lines=20,
                 bytes=400, is_test=False,
                 symbols=[dict(symbol=symbol, qualified=symbol, kind="function",
                               start_line=3, end_line=9)],
                 chunks=[dict(chunk_id="d" * 32, symbol=symbol, kind="function",
                              start_line=3, end_line=9, content_sha256=digest,
                              terms=terms)])]


# --------------------------------------------------------------- lifecycle

def test_schema_is_pinned_and_private(store, tmp_path):
    database = tmp_path / "private" / "store" / "memory.db"
    assert database.exists()
    if os.name != "nt":
        assert database.stat().st_mode & 0o077 == 0
    with sqlite3.connect(database) as db:
        assert db.execute("PRAGMA application_id").fetchone()[0] == 0x43474D32
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1


def test_foreign_project_rejected(store):
    with pytest.raises(MemoryError_):
        store.ensure_project("not-a-key", "github", "example/app")
    with pytest.raises(MemoryError_):
        store.ensure_project(project_id("github", "x"), "svn", "example/app")


def test_project_id_is_opaque_and_stable():
    first = project_id("github", "example/app")
    assert first == project_id("github", "example/app")
    assert first != project_id("local", "example/app")
    assert "example" not in first and len(first) == 32


# ------------------------------------------------------------- isolation

def test_knowledge_is_isolated_per_project(store):
    one = project_id("github", "example/one")
    two = project_id("github", "example/two")
    for pid, name in ((one, "example/one"), (two, "example/two")):
        store.ensure_project(pid, "github", name)
    store.index_commit(pid=one, commit_sha=COMMIT, files=index_rows())
    assert store.find_symbol(one, COMMIT, "handle")
    assert store.find_symbol(two, COMMIT, "handle") == []


def test_commits_do_not_leak_into_each_other(store, project):
    store.index_commit(pid=project, commit_sha=COMMIT, files=index_rows())
    assert store.find_symbol(project, COMMIT, "handle")
    assert store.find_symbol(project, OTHER, "handle") == []


def test_changed_file_is_reported_stale(store, project):
    store.index_commit(pid=project, commit_sha=COMMIT, files=index_rows())
    fresh = store.stale_paths(project, COMMIT, {"app/core.py": "c" * 64})
    assert fresh["changed"] == [] and fresh["missing"] == []
    stale = store.stale_paths(project, COMMIT, {"app/core.py": "f" * 64})
    assert stale["changed"] == ["app/core.py"]


def test_missing_file_is_reported_for_indexing(store, project):
    store.index_commit(pid=project, commit_sha=COMMIT, files=index_rows())
    report = store.stale_paths(project, COMMIT,
                              {"app/core.py": "c" * 64, "app/new.py": "e" * 64})
    assert report["missing"] == ["app/new.py"]


def test_invalidating_a_path_drops_its_symbols(store, project):
    store.index_commit(pid=project, commit_sha=COMMIT, files=index_rows())
    assert store.invalidate_paths(project, COMMIT, ["app/core.py"]) == 1
    assert store.find_symbol(project, COMMIT, "handle") == []


# ---------------------------------------------------------- verified facts

def test_unverified_outcome_cannot_be_recorded_as_verified(store, project):
    with pytest.raises(MemoryError_):
        store.record_experience(
            pid=project, run_id=None, task="fix", summary="guess",
            lesson="none", outcome="failed", evidence_kind="none",
            verified=True, commit_sha=COMMIT, paths=[])


def test_verified_outcome_requires_runtime_evidence(store, project):
    with pytest.raises(MemoryError_):
        store.record_experience(
            pid=project, run_id=None, task="fix", summary="static only",
            lesson="none", outcome="verified", evidence_kind="static_only",
            verified=True, commit_sha=COMMIT, paths=[])


def test_verified_experience_survives_a_restart(store, project, tmp_path):
    store.record_experience(
        pid=project, run_id=None, task="fix", summary="take dropped an item",
        lesson="recipes.take uses islice", outcome="verified",
        evidence_kind="runtime_tests", verified=True, commit_sha=COMMIT,
        paths=["more_itertools/recipes.py"])
    reopened = MemoryStore(store.project, directory=store.directory).migrate()
    kept = reopened.experiences(project, verified_only=True)
    assert len(kept) == 1 and kept[0]["verified"] == 1


def test_recall_prefers_verified_experience(store, project):
    store.record_experience(
        pid=project, run_id=None, task="fix", summary="unverified guess at parser",
        lesson="parser maybe", outcome="failed", evidence_kind="none",
        verified=False, commit_sha=COMMIT, paths=["parser.py"])
    store.record_experience(
        pid=project, run_id=None, task="fix", summary="parser fix proven",
        lesson="parser needs a trailing newline", outcome="verified",
        evidence_kind="runtime_tests", verified=True, commit_sha=COMMIT,
        paths=["parser.py"])
    recalled = store.recall(project, "parser trailing newline")
    assert recalled and recalled[0]["verified"] == 1


# ------------------------------------------------------- runs and resume

def test_run_checkpoints_persist_for_resume(store, project):
    run = store.start_run(pid=project, session_key=None, task="fix", mode="manual",
                          request="fix the parser", issue_number=None,
                          commit_sha=COMMIT, state="ANALYSING")
    store.checkpoint(run, "PLANNING", "ranked context", {"paths": ["parser.py"]})
    store.checkpoint(run, "EDITING", "awaiting proposal")
    reopened = MemoryStore(store.project, directory=store.directory).migrate()
    detail = reopened.get_run(run)
    assert [c["state"] for c in detail["checkpoints"]] == ["PLANNING", "EDITING"]
    assert json.loads(detail["checkpoints"][0]["payload"])["paths"] == ["parser.py"]
    assert reopened.resumable(project)[0]["run_id"] == run


def test_finished_run_is_not_resumable(store, project):
    run = store.start_run(pid=project, session_key=None, task="fix", mode="manual",
                          request="x", issue_number=None, commit_sha=COMMIT,
                          state="ANALYSING")
    store.finish_run(run, "VERIFIED")
    assert store.resumable(project) == []


def test_stop_reason_and_remediation_are_stored(store, project):
    run = store.start_run(pid=project, session_key=None, task="fix", mode="manual",
                          request="x", issue_number=None, commit_sha=COMMIT,
                          state="ANALYSING")
    store.finish_run(run, "BLOCKED", stop_code="SYMBOL_NOT_FOUND",
                     stop_reason="No definition found.",
                     remediation="Reindex the commit.")
    row = store.get_run(run)
    assert row["stop_code"] == "SYMBOL_NOT_FOUND"
    assert row["remediation"] == "Reindex the commit."


# ------------------------------------------------------------- sessions

def test_session_requires_a_pinned_commit_when_imported(store, project):
    with pytest.raises(MemoryError_):
        store.save_session(session_key="k" * 22, pid=project, branch="main",
                           commit_sha="", scope="archive",
                           snapshot_sha256="b" * 64, file_count=1, byte_count=1,
                           runtime="archive")


def test_expired_sessions_are_pruned(store, project):
    store.save_session(session_key="k" * 22, pid=project, branch="main",
                       commit_sha=COMMIT, scope="archive",
                       snapshot_sha256="b" * 64, file_count=1, byte_count=1,
                       runtime="archive", ttl_seconds=1)
    assert store.sessions(project, include_expired=True)
    with store._transaction() as db:
        db.execute("UPDATE repo_sessions SET expires_at=1")
    store.prune()
    assert store.sessions(project) == []


# --------------------------------------------------------------- privacy

def test_settings_can_disable_code_memory(store, project):
    store.update_settings(project, remember_code=False)
    counts = store.index_commit(pid=project, commit_sha=COMMIT, files=index_rows())
    assert counts["stored"] is False and counts["files"] == 0
    assert store.find_symbol(project, COMMIT, "handle") == []


def test_settings_can_disable_experience_memory(store, project):
    store.update_settings(project, remember_experiences=False)
    assert store.record_experience(
        pid=project, run_id=None, task="fix", summary="x", lesson="y",
        outcome="failed", evidence_kind="none", verified=False,
        commit_sha=COMMIT, paths=[]) is None
    assert store.experiences(project) == []


def test_forget_removes_only_the_requested_scope(store, project):
    store.index_commit(pid=project, commit_sha=COMMIT, files=index_rows())
    store.record_experience(pid=project, run_id=None, task="fix", summary="x",
                            lesson="y", outcome="failed", evidence_kind="none",
                            verified=False, commit_sha=COMMIT, paths=[])
    store.forget(project, scope="code")
    assert store.inspect(project)["counts"]["indexed_files"] == 0
    assert store.inspect(project)["counts"]["experiences"] == 1
    store.forget(project, scope="experiences")
    assert store.inspect(project)["counts"]["experiences"] == 0


def test_forget_all_removes_the_project(store, project):
    store.index_commit(pid=project, commit_sha=COMMIT, files=index_rows())
    store.forget(project, scope="all")
    assert store.projects() == []


def test_inspect_states_what_is_retained(store, project):
    detail = store.inspect(project)
    assert "no file contents" in detail["retained"]
    assert set(detail["counts"]) >= {"experiences", "verified_experiences",
                                     "indexed_files", "symbols", "chunks"}


def test_credentials_are_never_retained_as_terms():
    source = ('api_key = "AKIAIOSFODNN7EXAMPLE"\n'
              'def connect(host):\n'
              '    password = "hunter2hunter"\n'
              '    return Session(host)\n')
    terms = redaction.terms(source)
    assert "connect" in terms
    for banned in ("hunter2hunter", "akiaiosfodnn7example", "password", "api_key"):
        assert banned not in terms


def test_sensitive_lines_are_withheld_whole():
    text = 'token = "abcdefghijklmnop"\nvalue = 1\n'
    cleaned = redaction.withhold_lines(text)
    assert "abcdefghijklmnop" not in cleaned
    assert "value = 1" in cleaned


def test_absolute_paths_are_withheld():
    assert "/home/alice" not in redaction.withhold_lines("path = /home/alice/app")


def test_stored_terms_exclude_credentials(store, project):
    store.index_commit(pid=project, commit_sha=COMMIT,
                       files=index_rows(terms=redaction.terms(
                           'secret = "abcdefghijklmnop"\ndef handle(x): return x\n')))
    rows = store.chunks(project, COMMIT)
    assert "abcdefghijklmnop" not in rows[0]["terms"]


# --------------------------------------------------------------- vectors

def test_vectors_are_unit_length_and_round_trip():
    vector = embed(("handle", "request", "router"))
    assert len(vector) == DIMENSIONS
    assert abs(sum(v * v for v in vector) - 1.0) < 1e-6
    assert unpack(pack(vector)) == pytest.approx(vector, abs=1e-6)


def test_vector_blob_width_is_validated():
    with pytest.raises(ValueError):
        unpack(b"short")


def test_related_terms_score_above_unrelated():
    query = embed(("take", "iterable"))
    near = cosine(query, embed(("take", "islice", "iterable")))
    far = cosine(query, embed(("locale", "translation", "i18n")))
    assert near > far


@pytest.mark.parametrize("related", ["takeWhile", "take_while", "TakeWhile"])
def test_subtoken_overlap_is_found(related):
    """camelCase and snake_case split, so `take` reaches `takeWhile`."""
    assert cosine(embed(("take",)), embed((related,))) > 0


def test_lowercase_concatenation_is_not_split():
    """`takewhile` carries no boundary, so it is a different term, not a match.

    Recorded deliberately: exact symbol lookup, not the vector index, is what
    finds a symbol by name.
    """
    assert cosine(embed(("take",)), embed(("takewhile",))) == 0


def test_single_term_vectors_are_never_zero():
    for term in ("take", "get", "handle", "render", "i", "ab", "zzz"):
        assert any(embed((term,))), term


@pytest.mark.parametrize("backend", ["python", None])
def test_index_backends_agree(backend):
    rows = {"a": ("take", "islice"), "b": ("locale", "i18n"),
            "c": ("take", "iterable", "islice")}
    index = VectorIndex(backend=backend)
    for key, terms in rows.items():
        index.add(key, embed(terms))
    found = index.search(embed(("take", "islice")), 3)
    assert [key for key, _ in found][:1] == ["a"]
    assert all(score > 0 for _, score in found)


def test_empty_index_returns_nothing():
    assert VectorIndex().search(embed(("anything",)), 5) == []
