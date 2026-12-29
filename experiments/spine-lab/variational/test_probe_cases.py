"""Synthetic checks of the probe geometry and paired controls, without a fitter."""

import numpy as np
import probe_cases as probe
import pytest
from scipy.ndimage import label
from shell_phantom import _VIEWS


def _world(shape, affine):
    return np.indices(shape).reshape(3, -1).T @ affine[:3, :3].T + affine[:3, 3]


@pytest.mark.parametrize("seed", [21, 22, 23])
def test_perturbed_solid_and_signed_distance(seed):
    labels, affine = probe.label_map(seed)
    assert labels.dtype == np.uint8 and labels.shape == (35, 33, 31)
    assert label(labels)[1] == 1
    np.testing.assert_array_equal(affine[:3, :3], np.eye(3))
    np.testing.assert_array_equal(affine[:3, 3], [-17, -16, -15])
    truth = probe.distance(seed, _world(labels.shape, affine)).reshape(labels.shape)
    assert np.isfinite(truth).all() and truth[17, 16, 15] < 0 < truth[0, 0, 0]
    assert np.any((labels == 1) & (truth > 0)) and np.any((labels == 0) & (truth < 0))
    assert np.abs(truth[labels != (truth < 0)]).max() <= 0.15 + 0.65 + 0.4

    # Bisect rays through both the spherical regions and the smooth blends.
    rays = np.random.default_rng(seed).normal(size=(64, 3))
    high = 16 * rays / np.linalg.norm(rays, axis=1, keepdims=True)
    low = np.zeros_like(high)
    for _ in range(32):
        mid = (low + high) / 2
        inside = probe.distance(seed, mid) < 0
        low[inside], high[~inside] = mid[inside], mid[~inside]
    np.testing.assert_allclose(probe.distance(seed, mid), 0, atol=1e-8)
    h = 1e-5
    grad = [
        (probe.distance(seed, mid + v) - probe.distance(seed, mid - v)) / (2 * h)
        for v in h * np.eye(3)
    ]
    np.testing.assert_allclose(np.linalg.norm(grad, axis=0), 1, atol=1e-5)


def test_tilts_coverage_and_paired_signal():
    cases = probe.scenarios(21)
    assert set(cases) == {"oblique", "competing", "null"}
    labels, grid = probe.label_map(21)
    points = _world(labels.shape, grid)[labels.ravel() == 1]
    for view, base, other, control in zip(
        _VIEWS, cases["oblique"], cases["competing"], cases["null"], strict=True
    ):
        shape, spacing, centre, contrast = view
        image, affine = base
        for data, transform in (base, other, control):
            assert data.shape == shape and data.dtype == np.float32 and np.isfinite(data).all()
            np.testing.assert_array_equal(transform, affine)
        axes = affine[:3, :3]
        np.testing.assert_allclose(axes.T @ axes, np.diag(np.square(spacing)), atol=1e-12)
        assert np.linalg.det(axes) > 0 and np.all(axes[:, np.argmax(spacing)] != 0)
        np.testing.assert_allclose(
            affine[:3, 3] + axes @ (np.array(shape) // 2), centre, atol=1e-12
        )
        ijk = (points - affine[:3, 3]) @ np.linalg.inv(axes).T
        assert np.all(ijk > 1) and np.all(ijk < np.array(shape) - 2)

        xyz = _world(shape, affine)
        d = probe.distance(21, xyz)
        fraction = (image - control[0]).ravel() / contrast
        np.testing.assert_allclose(fraction[d < -3], 1, atol=0.01)
        np.testing.assert_allclose(fraction[d > 3], 0, atol=0.01)
        assert 0.35 < fraction[np.abs(d) < 0.2].mean() < 0.65
        extra = (other[0] - image).ravel() / contrast
        np.testing.assert_allclose(extra[xyz[:, 2] < 5], 0, atol=1e-5)
        assert extra[xyz[:, 2] > 9].max() > 1


def test_replay_and_shape_independence_of_null(monkeypatch):
    cases = probe.scenarios(22)
    for name, views in probe.scenarios(22).items():
        for (pixels, _), (expected, _) in zip(views, cases[name], strict=True):
            np.testing.assert_array_equal(pixels, expected)
    monkeypatch.setattr(probe, "distance", lambda seed, xyz: np.full(len(xyz), 100.0))
    empty = probe.scenarios(22)
    for (null, _), (again, _), (blank, _) in zip(
        cases["null"], empty["null"], empty["oblique"], strict=True
    ):
        assert null.std() > 0
        np.testing.assert_array_equal(null, again)
        np.testing.assert_array_equal(null, blank)
