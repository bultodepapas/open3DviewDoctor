"""Known transitions on analytic, synthetic transects."""

import numpy as np
import pytest
from bayes_gray import match
from elastic import SAMPLES
from scipy.special import ndtr


def _step(d):
    return ndtr((SAMPLES - d) / 0.5)


def _vote(rows, noise=0.06, wide=False):
    profiles = np.repeat(np.asarray(rows)[:, None], 9 if wide else 3, axis=1)
    return match(profiles, np.full(len(rows), 0.5), 1, noise, wide=wide)


def test_continuous_location_and_signed_contrast():
    x = _step(0.37)
    result = _vote([x, 3 - x, x[::-1]])
    np.testing.assert_allclose(result.shift, [0.37, 0.37, -0.37], atol=0.03)
    np.testing.assert_allclose(result.weight, result.weight[0])
    noisy = _vote([x], noise=0.25)
    assert 0 < noisy.weight[0] < result.weight[0] <= 1


def test_secondary_transition_and_ambiguity():
    # Equal-distance transitions leave the target ambiguous. A stronger,
    # distant transition should not pull the nearer one across zero.
    ambiguous = _step(-0.9) - _step(0.9)
    distinct = _step(-0.3) - 1.5 * _step(1.7)
    result = _vote([ambiguous, distinct, distinct[::-1]])
    assert result.weight[0] == 0
    assert np.all(result.weight[1:] > 0)
    np.testing.assert_allclose(result.shift[1:], [-0.3, 0.3], atol=0.07)


@pytest.mark.parametrize("wide,noise", [(False, 0.05), (True, 0.45)])
def test_reject_uninformative_traces_and_guard_offsets(wide, noise):
    result = _vote([np.ones_like(SAMPLES), SAMPLES / 4.8, _step(1.65)], noise, wide)
    assert not result.weight.any() and not result.shift.any()


def test_weak_pool_requires_bilateral_profile_support():
    profiles = np.tile(_step(0.4), (3, 9, 1))
    profiles[1, :4] *= -1
    profiles[2] *= 4
    result = match(profiles, np.full(3, 0.5), 1, 0.5, wide=True)
    assert result.weight[0] > 0 and not result.weight[1:].any()
    assert result.shift[0] == pytest.approx(0.4, abs=0.06)
