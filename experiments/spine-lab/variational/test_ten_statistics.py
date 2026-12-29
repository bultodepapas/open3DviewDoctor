"""Synthetic invariants for statistical reconstruction recipes."""

from types import SimpleNamespace

import numpy as np
import pytest
from ten_statistics import MODELS, _graph, _laplacian, _posterior


def _problem(pilot, target):
    return SimpleNamespace(
        pilot=pilot,
        spacing=np.array([1.2, 0.8, 0.9]),
        sigma=0.03,
        bound=1.0,
        gradient=lambda x: x - target,
    )


@pytest.mark.parametrize("model", MODELS.values())
def test_constant_fixed_point_and_response_to_data(model):
    pilot = np.full((5, 6, 7), 0.25, dtype="f")
    pilot.setflags(write=False)
    np.testing.assert_allclose(model(_problem(pilot, pilot)), pilot, atol=1.0e-6)
    result = model(_problem(pilot, 0.75))
    assert result.shape == pilot.shape
    assert np.all((result > pilot) & (result < 0.75))


@pytest.mark.parametrize("model", MODELS.values())
def test_sparse_distribution_and_repeatability(model):
    pilot = np.zeros((8, 7, 6), dtype="f")
    pilot[1, 1, 1] = 1
    pilot.setflags(write=False)
    p = _problem(pilot, 2 * pilot - 0.5)
    result = model(p)
    assert np.all((result >= -0.08) & (result <= 1.08))
    np.testing.assert_array_equal(result, model(p))


def test_mixture_uncertainty_includes_disagreement():
    # Two equally probable components, latent variance 1 and noise variance 1.
    # Conditional means are +/-1 and within-component variance is 1/2.
    mean = np.array([-2.0, 2.0])
    estimate, variance = _posterior(0, np.log([0.5, 0.5]), mean, np.full(2, 2), 1)
    assert estimate == pytest.approx(0)
    assert variance == pytest.approx(1.5)


def test_undirected_graph_is_positive_semidefinite_with_bounded_degree():
    rng = np.random.default_rng(17)
    pilot = rng.normal(0.3, 0.02, size=(8, 7, 6))
    edges = _graph(_problem(pilot, pilot))
    x, y = rng.normal(size=(2, *pilot.shape))
    lx, ly = _laplacian(x, edges), _laplacian(y, edges)
    assert np.sum(x * ly) == pytest.approx(np.sum(y * lx))
    assert 0 < np.sum(x * lx) <= 2 * np.sum(x**2)
    assert abs(lx.sum()) < 1.0e-10
    degree = np.zeros_like(x)
    for a, b, weight in edges:
        degree[a] += weight
        degree[b] += weight
    assert degree.max() <= 1 + 1.0e-10


def test_long_links_match_patches_without_periodic_wrap():
    pilot = np.zeros((10, 5, 6))
    x = pilot.copy()
    x[0, 2, 2] = 1

    def response():
        return _laplacian(x, _graph(_problem(pilot, pilot)))

    clean = response()
    assert clean[4, 2, 2] < 0
    assert clean[-1, 2, 2] == 0
    # Change only the context of the matching patch, leaving its centre at zero.
    pilot[4, 2, 3] = 1
    assert abs(response()[4, 2, 2]) < 0.01 * abs(clean[4, 2, 2])
