"""The retrieval benchmark is part of the suite, so a regression fails CI.

It is deterministic and offline: no model, network, container or clock.
"""
import pytest

from benchmarks import retrieval


@pytest.fixture(scope="module")
def rows():
    return retrieval.run()


def test_every_case_names_the_behaviour_it_records():
    for case in retrieval.CASES:
        assert case["recorded"].strip()
        assert case["target"] in case["files"]
        assert case["tests"] <= set(case["files"])


def test_cases_are_realistically_sized():
    """A four-file fixture cannot distinguish two selectors; a repository can."""
    for case in retrieval.CASES:
        assert len(case["files"]) >= 30, case["name"]


def test_hybrid_finds_every_target_definition(rows):
    missed = [row["name"] for row in rows if not row["v2"]["target"]]
    assert missed == []


def test_hybrid_co_retrieves_every_available_test(rows):
    missed = [row["name"] for row in rows if row["v2"]["tests"] is False]
    assert missed == []


def test_hybrid_matches_or_beats_the_previous_selector(rows):
    totals = retrieval.summary(rows)
    assert totals["v2"]["target"][0] >= totals["v1"]["target"][0]
    assert totals["v2"]["tests"][0] >= totals["v1"]["tests"][0]


def test_hybrid_returns_less_noise(rows):
    """Same recall with fewer irrelevant sources is the measurable win."""
    totals = retrieval.summary(rows)
    v1_noise = totals["v1"]["noise"][0] / max(1, totals["v1"]["noise"][1])
    v2_noise = totals["v2"]["noise"][0] / max(1, totals["v2"]["noise"][1])
    assert v2_noise < v1_noise / 2


def test_hybrid_sends_less_context(rows):
    totals = retrieval.summary(rows)
    assert totals["v2"]["noise"][1] < totals["v1"]["noise"][1]


def test_gitalk_case_excludes_localisation_tables(rows):
    row = next(r for r in rows if "gitalk" in r["name"])
    assert not [p for p in row["v2"]["noise_paths"] if "i18n" in p]


def test_report_renders_without_a_model(rows):
    text = retrieval.render(rows)
    assert "definition found" in text and "noise" in text


def test_exit_code_is_zero_while_v2_leads():
    assert retrieval.main([]) == 0
