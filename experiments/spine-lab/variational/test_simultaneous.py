"""Exact joint sign-flip counts on invented paired errors."""

import json

import numpy as np
import pytest
from simultaneous import simultaneous


def test_shared_flips_and_two_sided_maximum():
    # Differences have signs ++++ and +++-. Each column reaches 2 on two
    # disjoint flips. At least one reaches 1 on every flip, since their
    # unscaled signed sums cannot both vanish.
    old = [[1, 20], [1, 20], [1, 20], [1, 0]]
    new = [[0, 0], [0, 0], [0, 0], [0, 20]]
    result = simultaneous(old, new)
    assert result == {"n": 4, "p_raw": [2 / 16, 10 / 16], "p_max": [4 / 16, 1]}
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert simultaneous(new, old) == result


def test_repeated_metrics_preserve_the_adjustment():
    old = np.array([[0, 1], [2, 1], [3, 1], [4, 1]])
    new = np.array([[1, 0], [1, 2], [1, 0], [1, 0]])
    result = simultaneous(old, new)
    indices = [1, 0, 1]
    repeated = simultaneous(old[:, indices], new[:, indices])
    for key in ("p_raw", "p_max"):
        assert repeated[key] == [result[key][i] for i in indices]


def test_zero_differences_and_constant_metric():
    old = [[1, 2], [0, 2], [1, 2]]
    new = [[0, 2], [0, 2], [0, 2]]
    assert simultaneous(old, new) == {"n": 3, "p_raw": [0.5, 1], "p_max": [0.5, 1]}
    assert simultaneous([[0]], [[0]]) == {"n": 1, "p_raw": [1], "p_max": [1]}


def test_unequal_magnitudes_and_extreme_scales():
    # Only the two matching signs attain the observed absolute sum.
    assert simultaneous([[1e-300], [1e300]], [[0], [0]]) == {
        "n": 2,
        "p_raw": [0.5],
        "p_max": [0.5],
    }


def test_full_enumeration_at_seed_limit():
    result = simultaneous(np.ones((16, 1)), np.zeros((16, 1)))
    assert result == {"n": 16, "p_raw": [2 / 65536], "p_max": [2 / 65536]}


@pytest.mark.parametrize(
    "old, new",
    [
        ([1, 2], [2, 1]),
        ([[1, 2]], [[1], [2]]),
        (np.empty((0, 2)), np.empty((0, 2))),
        ([[]], [[]]),
        ([[1]] * 17, [[0]] * 17),
        ([[-1]], [[0]]),
        ([[0]], [[np.nan]]),
        ([[np.inf]], [[0]]),
        ([[1j]], [[1]]),
        ([[1]], [["1"]]),
    ],
)
def test_invalid_errors(old, new):
    with pytest.raises(ValueError):
        simultaneous(old, new)
