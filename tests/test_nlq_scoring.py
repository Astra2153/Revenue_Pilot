"""Unit tests for the evaluation's scoring helpers (no database, no LLM)."""

import pytest

from nlq_eval.scoring import canonical, pct, results_match, wilson_interval


def test_wilson_matches_published_values():
    # Reference values for the Wilson score interval at z = 1.96.
    lo, hi = wilson_interval(30, 30)
    assert lo == pytest.approx(0.8865, abs=1e-3) and hi == 1.0
    lo, hi = wilson_interval(0, 30)
    assert lo == 0.0 and hi == pytest.approx(0.1135, abs=1e-3)
    lo, hi = wilson_interval(5, 10)
    assert lo == pytest.approx(0.2366, abs=1e-3) and hi == pytest.approx(0.7634, abs=1e-3)


def test_wilson_with_no_data_claims_nothing():
    assert wilson_interval(0, 0) == (0.0, 1.0)


def test_wilson_never_gives_a_zero_width_interval_for_a_perfect_score():
    lo, hi = wilson_interval(40, 40)
    assert hi - lo > 0.05


@pytest.mark.parametrize("a,b", [
    (2025, "2025"), (2025, 2025.0), (1234.5, "1234.50"), (0.1 + 0.2, 0.3),
    ("2025-03-01", "2025-03-01T00:00:00"), ("2025-03-01", "2025-03-01 00:00:00+00"),
    ("North America ", "North America"),
])
def test_canonical_treats_equivalent_cells_as_equal(a, b):
    assert canonical(a) == canonical(b)


def test_canonical_keeps_real_differences():
    assert canonical(100.01) != canonical(100.02)
    assert canonical("Europe") != canonical("europe")
    assert canonical("2025-03-01T09:30:00") != canonical("2025-03-01")


REF = [{"region": "Europe", "total": 10.0}, {"region": "Asia", "total": 7.5}]


def test_match_ignores_column_names_and_row_order():
    cand = [{"area": "Asia", "revenue": 7.5}, {"area": "Europe", "revenue": 10}]
    assert results_match(REF, cand)


def test_match_allows_extra_columns():
    cand = [{"region": "Europe", "n": 3, "total": 10.0}, {"region": "Asia", "n": 9, "total": 7.5}]
    assert results_match(REF, cand)


def test_mismatch_when_a_value_differs():
    assert not results_match(REF, [{"region": "Europe", "total": 10.0}, {"region": "Asia", "total": 7.6}])


def test_mismatch_when_values_are_paired_with_the_wrong_rows():
    # Same regions, same totals, but swapped: every column matches on its own, the rows do not.
    assert not results_match(REF, [{"region": "Europe", "total": 7.5}, {"region": "Asia", "total": 10.0}])


def test_mismatch_on_row_count():
    assert not results_match(REF, REF + [{"region": "Africa", "total": 1.0}])
    assert not results_match(REF, [])


def test_mismatch_when_a_required_column_is_missing():
    assert not results_match(REF, [{"region": "Europe"}, {"region": "Asia"}])


def test_key_columns_let_the_model_omit_supporting_columns():
    # "Which region has the highest total?" -- the name is the answer; the total is optional.
    ref = [{"region": "Europe", "total": 10.0}]
    assert results_match(ref, [{"region": "Europe"}], key=["region"])
    assert not results_match(ref, [{"region": "Asia"}], key=["region"])


def test_ordered_comparison():
    reverse = list(reversed(REF))
    assert results_match(REF, reverse)
    assert not results_match(REF, reverse, ordered=True)


def test_two_columns_with_identical_values_still_match():
    ref = [{"a": 1, "b": 1}, {"a": 2, "b": 2}]
    assert results_match(ref, [{"x": 1, "y": 1}, {"x": 2, "y": 2}])


def test_empty_results_match_each_other():
    assert results_match([], [])


def test_pct_always_shows_count_and_interval():
    assert pct(30, 30) == "100.0% (30/30, 95% CI 88.6-100.0%)"
    assert pct(0, 0) == "n/a (0 cases)"
