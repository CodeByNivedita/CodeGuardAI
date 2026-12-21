"""Capacity: what size of repository is handled, and what happens past it.

The rule under test is not "bigger is better" — it is that the system never
silently returns a partial repository. Past a budget it says which budget, by
how much, and what to do.
"""
import errno

import pytest

from codeguard.security import source_reader
from codeguard.security.inventory import DEPTH
from dashboard import github_import, multi_scan, python_view


def module(index, lines=12):
    body = []
    for i in range(lines):
        body += [f"def handler_{index}_{i}(value):", f"    return value + {i}", ""]
    return "\n".join(body).encode()


def repo(count, prefix="pkg", lines=12):
    return {f"{prefix}/group{i // 40}/part{i % 5}/file_{i}.py": module(i, lines)
            for i in range(count)}


# ------------------------------------------------------- documented capacity

def test_documented_limits_are_consistent():
    """The scanner must not advertise a per-file size the readers would reject."""
    assert multi_scan.MAX_FILE == source_reader.EACH
    assert source_reader.TOTAL <= multi_scan.MAX_BYTES
    assert source_reader.FILES <= multi_scan.MAX_FILES


def test_symbol_indexer_matches_the_scanner_file_limit():
    from codeguard.intelligence import symbols
    assert symbols.MAX_SOURCE_BYTES == multi_scan.MAX_FILE


def test_a_mid_sized_library_is_scanned_whole():
    """Roughly the shape of a real library: hundreds of modules, a few MB."""
    report, _ = multi_scan.scan(repo(600))
    assert report["scanned"] == 600
    assert report["truncated"] is False
    assert report["limit_hit"] == ""


def test_a_large_application_is_scanned_whole():
    report, _ = multi_scan.scan(repo(1800))
    assert report["scanned"] == 1800
    assert report["truncated"] is False


# -------------------------------------------------- honest about truncation

def test_file_count_budget_is_reported_not_hidden():
    report, _ = multi_scan.scan(repo(multi_scan.MAX_FILES + 120))
    assert report["scanned"] == multi_scan.MAX_FILES
    assert report["truncated"] is True
    assert "120 file(s) were not scanned" in report["limit_hit"]
    assert "at most %d files" % multi_scan.MAX_FILES in report["limit_hit"]


def test_byte_budget_is_reported(monkeypatch):
    monkeypatch.setattr(multi_scan, "MAX_BYTES", 40_000)
    report, _ = multi_scan.scan(repo(200))
    assert report["truncated"] is True
    assert "MB of source" in report["limit_hit"]


def test_oversized_file_is_reported(monkeypatch):
    monkeypatch.setattr(multi_scan, "MAX_FILE", 400)
    report, _ = multi_scan.scan({"pkg/big.py": b"x = 1\n" * 500,
                                 "pkg/small.py": b"def f():\n    return 1\n"})
    assert report["truncated"] is True
    assert "per-file limit" in report["limit_hit"]


def test_truncation_names_an_action():
    report, _ = multi_scan.scan(repo(multi_scan.MAX_FILES + 5))
    assert "Select a folder" in report["limit_hit"]


def test_untruncated_scan_claims_nothing():
    report, _ = multi_scan.scan(repo(20))
    assert report["truncated"] is False and report["limit_hit"] == ""


def test_findings_truncation_is_flagged_separately(monkeypatch):
    monkeypatch.setattr(multi_scan, "MAX_FINDINGS", 3)
    broken = {f"pkg/f{i}.py": b"def f(:\n" for i in range(12)}
    report, _ = multi_scan.scan(broken)
    assert report["findings_truncated"] is True
    assert len(report["findings"]) <= 3


# --------------------------------------------------- source-only snapshot

def entry(path, size=200):
    return dict(path=path, type="blob", mode="100644", size=size,
                sha="a" * 40)


def test_source_snapshot_reports_the_file_count_limit():
    dropped = dict(ineligible=0, duplicate=0, over_total=0, over_file=0,
                   over_count=37)
    reason = python_view.limit_reason(dropped, False)
    assert "37 more files" in reason and "at most %d files" % source_reader.FILES in reason


def test_source_snapshot_reports_the_byte_limit():
    dropped = dict(ineligible=0, duplicate=0, over_total=9, over_file=0,
                   over_count=0)
    reason = python_view.limit_reason(dropped, False)
    assert "9 more files" in reason
    assert "%d MB" % (source_reader.TOTAL // (1024 * 1024)) in reason


def test_source_snapshot_reports_a_truncated_listing():
    reason = python_view.limit_reason(
        dict(ineligible=0, duplicate=0, over_total=0, over_file=0, over_count=0),
        True)
    assert "listing was truncated" in reason


def test_source_snapshot_is_silent_when_complete():
    assert python_view.limit_reason(
        dict(ineligible=0, duplicate=0, over_total=0, over_file=0,
             over_count=0), False) == ""


def test_deep_paths_are_eligible_within_the_depth_limit():
    """A real package nests deeper than four segments."""
    assert DEPTH >= 6
    path = "/".join(["pkg"] * (DEPTH - 1) + ["mod.py"])
    assert python_view.eligible(entry(path)) is True


def test_paths_past_the_depth_limit_are_refused():
    path = "/".join(["pkg"] * (DEPTH + 2) + ["mod.py"])
    assert python_view.eligible(entry(path)) is False


def test_oversized_blob_is_refused():
    assert python_view.eligible(entry("pkg/mod.py", source_reader.EACH + 1)) is False
    assert python_view.eligible(entry("pkg/mod.py", source_reader.EACH)) is True


# ------------------------------------------------------- disk and OS errors

@pytest.mark.parametrize("code,expected", [
    (errno.ENOSPC, "free disk space"),
    (errno.EACCES, "Permission denied"),
    (errno.ENAMETOOLONG, "too long"),
    (errno.EMFILE, "Too many open files"),
])
def test_os_errors_explain_themselves(code, expected):
    """A bare 'OS code 28' told the user nothing actionable."""
    message = github_import.failure(OSError(code, "x"))
    assert expected.lower() in message.lower()
    # A recognised cause is explained in words; the raw number adds nothing.
    assert "OS code" not in message


def test_unknown_os_error_still_names_the_code():
    message = github_import.failure(OSError(9999, "x"))
    assert "9999" in message and "disk space" in message


def test_archive_limit_message_matches_the_limit():
    message = github_import.failure(ValueError("Download too large"))
    assert str(github_import.LIMIT // 1_000_000) in message


# ------------------------------------------------------------ index cache

def test_repeated_indexing_reuses_the_parsed_snapshot():
    from codeguard.intelligence import indexer
    indexer._CACHE.clear()
    files = repo(60)
    first, report = indexer.index_sources_cached(files)
    again, _ = indexer.index_sources_cached(files)
    assert again is first
    assert report["files"] == 60


def test_changed_source_is_reindexed():
    from codeguard.intelligence import indexer
    indexer._CACHE.clear()
    files = repo(20)
    first, _ = indexer.index_sources_cached(files)
    files["pkg/group0/part0/file_0.py"] = b"def changed():\n    return 1\n"
    again, _ = indexer.index_sources_cached(files)
    assert again is not first


def test_index_cache_is_bounded():
    from codeguard.intelligence import indexer
    indexer._CACHE.clear()
    for i in range(indexer._CACHE_MAX + 3):
        indexer.index_sources_cached(repo(5, prefix="r%d" % i))
    assert len(indexer._CACHE) <= indexer._CACHE_MAX
