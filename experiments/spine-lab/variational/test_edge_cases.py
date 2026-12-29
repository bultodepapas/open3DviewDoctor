"""Check the synthetic geometry, sampling and matched no-interface control in isolation."""

import edge_cases as edges
import numpy as np
import pytest
from scipy.ndimage import label
from shell_phantom import _VIEWS, _grid


@pytest.mark.parametrize("seed", [24, 25, 26])
def test_unique_radial_crossing_and_unit_surface_gradient(seed):
    rays = np.random.default_rng(seed).normal(size=(128, 3))
    rays /= np.linalg.norm(rays, axis=1, keepdims=True)
    assert np.all(edges.distance(seed, np.zeros_like(rays)) < 0)
    # Away from the origin the field must be affine and increasing along each ray.
    d1 = edges.distance(seed, rays)
    d24 = edges.distance(seed, 24 * rays)
    assert np.all((d1 < 0) & (d24 > 0))
    np.testing.assert_allclose(edges.distance(seed, 12.5 * rays), (d1 + d24) / 2, atol=1e-12)
    surface = rays * (1 - 23 * d1 / (d24 - d1))[:, None]
    np.testing.assert_allclose(edges.distance(seed, surface), 0, atol=1e-12)
    h = 1e-5
    grad = [
        (edges.distance(seed, surface + v) - edges.distance(seed, surface - v)) / (2 * h)
        for v in h * np.eye(3)
    ]
    np.testing.assert_allclose(np.linalg.norm(grad, axis=0), 1, atol=1e-6)


@pytest.mark.parametrize("seed", [24, 25, 26])
def test_start_is_translated_on_the_fixed_label_grid(seed):
    labels, affine = edges.label_map(seed)
    xyz, expected = _grid((35, 33, 31), (1, 1, 1), (0, 0, 0))
    np.testing.assert_array_equal(affine, expected)
    assert labels.dtype == np.uint8 and label(labels)[1] == 1
    truth = edges.distance(seed, xyz) < 0
    start = labels.ravel() == 1
    assert np.any(start & ~truth) and np.any(truth & ~start)
    # The analytic shape has zero centroid by symmetry. Allow for rasterization.
    assert np.linalg.norm(xyz[start].mean(axis=0)) == pytest.approx(0.9, abs=0.1)


def test_near_and_far_differ_only_around_the_outer_edge():
    cases = edges.scenarios(24)
    assert set(cases) == {"near", "far", "empty"}
    for view, near, far, empty in zip(
        _VIEWS, cases["near"], cases["far"], cases["empty"], strict=True
    ):
        shape, spacing, centre, contrast = view
        xyz, expected = _grid(shape, spacing, centre)
        for image, affine in (near, far, empty):
            np.testing.assert_array_equal(affine, expected)
            assert image.dtype == np.float32 and image.shape == shape and np.isfinite(image).all()
        d = edges.distance(24, xyz)
        close, distant = [((image - empty[0]) / contrast).ravel() for image, _ in (near, far)]
        np.testing.assert_allclose(distant[d < -3], 1, atol=0.001)
        np.testing.assert_allclose(close[d > 7], distant[d > 7], atol=1e-5)
        assert np.ptp(distant[d > 7]) > 0.5
        assert np.all(close >= distant)
        assert np.mean((close - distant)[(d > 1.55) & (d < 2.45)]) > 0.5


def test_replay_and_paired_background_without_shape(monkeypatch):
    cases = edges.scenarios(25)
    for name, pairs in edges.scenarios(25).items():
        for (image, _), (expected, _) in zip(pairs, cases[name], strict=True):
            np.testing.assert_array_equal(image, expected)

    # Filling all space switches off both transitions and leaves a known constant.
    monkeypatch.setattr(edges, "distance", lambda seed, xyz: np.full(len(xyz), -100.0))
    full = edges.scenarios(25)
    for i, (*_, contrast) in enumerate(_VIEWS):
        empty = cases["empty"][i][0]
        assert empty.std() > 0
        np.testing.assert_array_equal(full["empty"][i][0], empty)
        for name in ("near", "far"):
            np.testing.assert_allclose(full[name][i][0] - empty, contrast, atol=2e-5, rtol=0)
