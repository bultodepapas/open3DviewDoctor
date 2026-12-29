"""Hand-computable synthetic seed comparisons."""

import numpy as np
import pytest
from paired_stats import summarize


def test_ratio_of_means_and_paired_percentile_endpoints():
    # Seed means 2 -> 1 and 6 -> 7.5. Each endpoint has probability 1/4.
    result = summarize([[1, 3], [4, 8]], [[1, 1], [7, 8]])
    assert result == {
        "before": 4.0,
        "after": 4.25,
        "reduction_pct": -6.25,
        "ci95_pct": [-25.0, 50.0],
        "wins": 1,
        "ties": 0,
        "losses": 1,
        "p_sign": 1.0,
        "n": 2,
    }
    assert all(type(value) in (int, float, list) for value in result.values())
    assert all(type(bound) is float for bound in result["ci95_pct"])


def test_repeated_stresses_do_not_add_independent_trials():
    old = np.full((8, 2), 4.0)
    new = np.array([[0, 6]] * 5 + [[2, 8], [0, 8], [4, 4]])
    result = summarize(old, new)
    assert (result["wins"], result["ties"], result["losses"]) == (5, 2, 1)
    assert result["p_sign"] == pytest.approx(2 * (1 + 6) / 2**6)
    assert result == summarize(np.tile(old, (1, 11)), np.tile(new, (1, 11)))


def test_deterministic_interval_retains_pairing():
    old = np.arange(1, 65).reshape(32, 2)
    assert summarize(old, old / 2)["ci95_pct"] == [50.0, 50.0]
    result = summarize(old, old[::-1])
    assert result == summarize(old, old[::-1])
    assert result["ci95_pct"][0] < 0 < result["ci95_pct"][1]


def test_tolerance_is_absolute_and_all_ties_have_unit_p():
    result = summarize([[0], [1], [1e-10]], [[1e-10], [1 + 1e-12], [0]])
    assert result["ties"] == 3
    assert result["p_sign"] == 1.0
    assert summarize([[1e6]], [[1e6 + 1e-5]])["losses"] == 1


def test_zero_baseline_draws_are_excluded_from_the_interval_only():
    result = summarize([[0], [2]], [[1], [1]])
    assert result["ci95_pct"] == [0.0, 50.0]
    assert result["reduction_pct"] == 0.0
    assert result["wins"] == result["losses"] == 1
    with pytest.raises(ValueError, match="zero mean baseline"):
        summarize([[0], [0]], [[0], [1]])


@pytest.mark.parametrize(
    "old, new",
    [
        ([1, 2], [1, 2]),
        ([[1, 2]], [[1], [2]]),
        (np.empty((0, 2)), np.empty((0, 2))),
        ([[]], [[]]),
        ([[np.inf]], [[1]]),
        ([[1]], [[np.nan]]),
        ([[-1, 3]], [[1, 2]]),
        ([[1]], [[1j]]),
        ([[1e-250]], [[1e250]]),
    ],
)
def test_invalid_pairs_raise(old, new):
    with pytest.raises(ValueError):
        summarize(old, new)
