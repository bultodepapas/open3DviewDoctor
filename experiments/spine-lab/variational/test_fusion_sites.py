"""Analytic chart checks independent of hidden image generation."""

import numpy as np
import pytest
from fusion_sites import predict


def test_uniform_footprint_recovers_a_blurred_quadratic_minimum():
    # Expected value of a quadratic under isotropic perturbations of SD 1.3.
    a = np.arange(4) * np.pi / 4
    u, v = (z[:, None] * np.array([-3.0, 0, 3.0]) for z in (np.cos(a), np.sin(a)))
    r2 = u**2 + v**2
    y = 0.12 + 0.024 * u - 0.05 * v + 0.05 * (r2 + 2 * 1.3**2)
    sd = np.hypot(0.05, 0.018 * r2)
    samples = np.stack((u, v, y, sd, np.ones_like(u)), axis=-1)[None]
    samples[:, 0, 1] = 0  # Withhold the first stack's central value.
    mu, scale = predict(samples)
    assert mu[0] == pytest.approx(0.12, abs=0.01)
    assert mu[0] < y.min()
    assert scale[0] > 0


def test_coincident_samples_share_a_registration_shift_within_a_stack():
    # The intercept absorbs the full constant observation in either model.
    # The unused Hessian retains its prior, with posterior model probability 1/2.
    chart = np.zeros((1, 3, 3, 5))
    chart[:, 0] = [0, 0, 0.25, 0.04, 1]
    for s, stacks in ((chart, 1), (chart.swapaxes(1, 2), 3)):
        mu, scale = predict(s)
        np.testing.assert_allclose(mu, 0.25)
        expected = 0.04**2 / 3 + 0.04**2 / stacks + 0.5 * 2 * 0.05**2
        np.testing.assert_allclose(scale**2, expected)


def test_invariance_to_rotation_polarity_reordering_and_missing_values():
    rng = np.random.default_rng(133)
    n, k = 1040, 5
    samples = np.zeros((n, k, 3, 5))
    x = rng.normal(size=(n, k, 3, 2))
    samples[..., :2] = x
    samples[..., 2] = 0.06 * x[..., 0] ** 2 + rng.normal(0, 0.04, (n, k, 3))
    samples[..., 3] = rng.choice([0, 0.04, 0.09], size=(n, k, 3))
    samples[:, 0, 0, 3] = 0.07
    samples[..., 4] = np.where(samples[..., 3] > 0, 1, 0)
    original = samples.copy()
    mu, sd = predict(samples)
    np.testing.assert_array_equal(samples, original)
    samples[..., :2] = x @ [[0.6, 0.8], [-0.8, 0.6]]
    samples[..., 2] = 0.25 - samples[..., 2]
    samples[:, ::2, :, 4] *= -1
    samples[samples[..., 3] == 0] = [9, -8, 11, 0, 0]
    other = predict(samples[::-1, ::-1, ::-1])
    np.testing.assert_allclose(other, [0.25 - mu[::-1], sd[::-1]], atol=1e-11)


@pytest.mark.parametrize("n,k", [(0, 4), (5, 0), (4, 3)])
def test_no_estimate_on_empty_rows(n, k):
    mu, sd = predict(np.zeros((n, k, 3, 5)))
    np.testing.assert_array_equal(mu, np.zeros(n))
    np.testing.assert_array_equal(sd, np.full(n, 10))


def test_invalid_charts():
    with pytest.raises(ValueError):
        predict(np.zeros((2, 3, 5)))
    for invalid in (-1.0, np.nan):
        samples = np.zeros((1, 1, 3, 5))
        samples[0, 0, 0, 3] = invalid
        with pytest.raises(ValueError):
            predict(samples)
