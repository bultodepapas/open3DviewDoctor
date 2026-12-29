"""Synthetic checks for tangent-plane interpolation and its uncertainty."""

import numpy as np
import pytest
from cross_gp import predict


def test_single_plane_uncertainty_includes_extrapolation():
    distance = np.array([0, 1, 3, 15])
    x = np.zeros((4, 1, 2))
    x[:, 0, 1] = distance
    mu, unc = predict(x, np.full((4, 1), -0.4), np.full((4, 1), 0.08), [5], length=3.0)
    r = np.sqrt(3) * distance / 3
    expected = 0.08**2 + 0.10**2 + 2 * 0.35**2 * (1 - (1 + r) * np.exp(-r))
    np.testing.assert_allclose(mu, -0.4)
    np.testing.assert_allclose(unc**2, expected)
    assert np.all(np.diff(unc) > 0)


def test_registration_is_shared_only_within_one_acquisition():
    x = np.zeros((1, 6, 2))
    args = x, np.full((1, 6), 0.24), np.full((1, 6), 0.06)
    for count in (1, 2, 3, 6):
        mu, unc = predict(*args, np.arange(6) % count, registration=0.14)
        np.testing.assert_allclose(mu, 0.24)
        np.testing.assert_allclose(unc**2, 0.14**2 / count + 0.06**2 / 6)


def test_matches_ordinary_kriging_on_orthogonal_planes():
    # Independently solve the augmented covariance equations with an intercept.
    x = np.array([[-2, 0], [1.5, 0], [0, -1], [0, 2.5]])
    group = np.array([0, 0, 3, 3])
    sd = np.array([0.1, 0.14, 0.09, 0.1])
    y = np.array([0.13, 0.18, 0.14, 0.21])
    points = np.vstack((x, [0, 0]))
    r = np.linalg.norm(points[:, None] - points, axis=2) * np.sqrt(3) / 4
    kernel = 0.35**2 * (1 + r) * np.exp(-r)
    observed = kernel[:-1, :-1] + np.diag(sd**2) + 0.1**2 * (group[:, None] == group)
    system = np.ones((5, 5))
    system[:4, :4], system[4, 4] = observed, 0
    anchor = kernel[:-1, -1]
    solution = np.linalg.solve(system, np.r_[anchor, 1])
    weights = solution[:-1]
    assert weights.min() > 0
    mu, unc = predict(x[None], y[None], sd[None], group)
    np.testing.assert_allclose(mu, weights @ y)
    np.testing.assert_allclose(unc**2, 0.35**2 - weights @ anchor - solution[-1])


def test_uncertainty_tracks_error_on_draws_from_the_assumed_model():
    rng = np.random.default_rng(583)
    n = 30000
    points = np.array([[-2, 0], [1.5, 0], [0, -1], [0, 2.5], [0, 0]])
    group = np.array([0, 0, 1, 1])
    sd = np.array([0.1, 0.14, 0.09, 0.1])
    r = np.linalg.norm(points[:, None] - points, axis=2) * np.sqrt(3) / 4
    kernel = 0.35**2 * (1 + r) * np.exp(-r)
    latent = rng.multivariate_normal(np.full(5, 0.15), kernel, n)
    observed = latent[:, :4] + rng.normal(0, 0.1, size=(n, 2))[:, group]
    observed += rng.normal(0, sd, size=(n, 4))
    x = np.broadcast_to(points[:4], (n, 4, 2))
    mu, unc = predict(x, observed, np.broadcast_to(sd, observed.shape), group)
    error = mu - latent[:, -1]
    assert np.mean(error**2) == pytest.approx(np.mean(unc**2), rel=0.05)
    assert np.mean(np.abs(error) < 1.96 * unc) == pytest.approx(0.95, abs=0.01)


def test_unusable_samples_and_empty_rows():
    x = np.zeros((2, 5, 2))
    x[0, 2] = np.nan
    y = np.array([[0.3, 1e20, 9, np.nan, 5], [1, 2, 3, 4, 5]])
    sd = np.array([[0.1, 0, 0.1, 0.1, np.inf], [0, 0, 0, 0, 0]])
    mu, unc = predict(x, y, sd, np.arange(5))
    np.testing.assert_allclose(mu, [0.3, 0])
    np.testing.assert_allclose(unc, [np.hypot(0.1, 0.1), 10])
    for n, k in [(0, 6), (2, 0)]:
        result = predict(np.zeros((n, k, 2)), np.zeros((n, k)), np.zeros((n, k)), np.arange(k))
        assert all(a.shape == (n,) for a in result)
        np.testing.assert_array_equal(result[1], np.full(n, 10))


def test_false_precision_on_one_plane_and_unresolved_pair():
    x = np.array([[[0.25, 0], [1.5, 0], [-1.5, 0], [0, 0.5], [0, 1.5], [0, -1.5]]])
    sd = np.array([[0.001] + [0.08] * 5])
    y = np.full((1, 6), 0.22)
    group = [0] * 3 + [1] * 3
    _, baseline = predict(x, y, sd, group)
    y[0, 0] += 1
    mu, unc = predict(x, y, sd, group)
    assert abs(mu[0] - 0.22) < 0.02
    assert unc[0] > baseline[0]
    mu, unc = predict(np.zeros((1, 2, 2)), [[-0.5, 0.5]], [[0.01, 0.01]], [1, 2])
    assert abs(mu[0]) < 1e-12 and unc[0] > 0.5


def test_bounded_invariant_to_reordering_rotation_and_offset_across_chunks():
    rng = np.random.default_rng(845)
    n, k = 1050, 12
    x = rng.normal(size=(n, k, 2)) + [2, 1]
    group = np.arange(k) // 3
    sd = rng.choice([0, 0.01, 0.06, 0.11], size=(n, k))
    sd[:, :2] = 0.02
    y = 0.05 * x[:, :, 0] + rng.normal(0, 0.08, size=(n, k))
    mu, unc = predict(x, y, sd, group)
    assert np.all(mu >= np.where(sd > 0, y, np.inf).min(1) - 1e-12)
    assert np.all(mu <= np.where(sd > 0, y, -np.inf).max(1) + 1e-12)
    assert np.all(unc > 0)
    p = rng.permutation(k)
    rotated = x[:, p] @ [[0.6, 0.8], [-0.8, 0.6]]
    actual = predict(rotated, 0.12 - y[:, p], sd[:, p], group[p])
    np.testing.assert_allclose(actual, [0.12 - mu, unc], atol=1e-12)


@pytest.mark.parametrize("params", [{"length": 0}, {"registration": -1}, {"length": np.nan}])
def test_invalid_scales(params):
    with pytest.raises(ValueError):
        predict(np.zeros((1, 1, 2)), [[0]], [[0.1]], [2], **params)
