"""Analytic and sampling checks for the tilted synthetic family, without a fit."""

import numpy as np
import pytest
import tilt_cases as tilt
from reverse_check import boundary
from scipy.ndimage import label
from scipy.spatial.transform import Rotation
from shell_phantom import _VIEWS, _grid


@pytest.mark.parametrize("seed", [30, 31, 32])
def test_skew_radial_zero_and_unit_surface_gradient(seed):
    # Along each rotated principal axis the fourth root reduces to absolute value.
    frame = Rotation.from_euler("xyz", (19, -24, 31), degrees=True)
    axes = np.array([9.3, 7.9, 6.5]) + np.random.default_rng(seed).uniform(-0.35, 0.35, 3)
    skew = np.array([0.12, -0.09, 0.05])
    for sign in (-1, 1):
        intercepts = frame.apply(np.diag(sign * axes / (1 + sign * skew)))
        np.testing.assert_allclose(tilt.distance(seed, intercepts), 0, atol=1e-12)

    points = boundary(lambda xyz: tilt.distance(seed, xyz), count=256)
    assert np.all(np.linalg.norm(points, axis=1) < 14)
    assert np.all(tilt.distance(seed, 0.99 * points) < 0)
    assert np.all(tilt.distance(seed, 1.01 * points) > 0)
    h = 1e-5
    gradient = [
        (tilt.distance(seed, points + v) - tilt.distance(seed, points - v)) / (2 * h)
        for v in h * np.eye(3)
    ]
    np.testing.assert_allclose(np.linalg.norm(gradient, axis=0), 1, atol=1e-6)


@pytest.mark.parametrize("seed", [30, 31, 32])
def test_label_offsets_and_matched_views(seed):
    labels, grid = tilt.label_map(seed)
    xyz, expected = _grid((35, 33, 31), (1, 1, 1), (0, 0, 0))
    np.testing.assert_array_equal(grid, expected)
    assert labels.shape == (35, 33, 31) and labels.dtype == np.uint8
    assert label(labels)[1] == 1
    start = labels.ravel() == 1
    truth = tilt.distance(seed, xyz)
    assert np.any(start & (truth > 0)) and np.any(~start & (truth < 0))
    assert np.max(np.abs(truth[start != (truth < 0)])) <= 0.75 + 0.4

    cases = tilt.scenarios(seed)
    assert set(cases) == {"tilt", "blur", "carrier"}
    for view, clear, soft, carrier in zip(
        _VIEWS, cases["tilt"], cases["blur"], cases["carrier"], strict=True
    ):
        shape, spacing, centre, contrast = view
        noise, affine = carrier
        for image, transform in (clear, soft, carrier):
            assert image.shape == shape and image.dtype == np.float32 and np.isfinite(image).all()
            np.testing.assert_array_equal(transform, affine)
        axes = affine[:3, :3]
        np.testing.assert_allclose(axes.T @ axes, np.diag(np.square(spacing)), atol=1e-12)
        assert np.linalg.det(axes) > 0 and np.all(axes[:, np.argmax(spacing)] != 0)
        np.testing.assert_allclose(
            affine[:3, 3] + axes @ (np.array(shape) // 2), centre, atol=1e-12
        )
        ijk = (xyz[start] - affine[:3, 3]) @ np.linalg.inv(axes).T
        assert np.all(ijk > 1) and np.all(ijk < np.array(shape) - 2)

        world = np.indices(shape).reshape(3, -1).T @ axes.T + affine[:3, 3]
        d = tilt.distance(seed, world)
        noise_sd = np.diff(noise, axis=np.argmin(spacing)).std() / np.sqrt(2)
        assert noise_sd == pytest.approx(4, abs=0.1)
        sharp = (clear[0] - noise).ravel() / contrast
        blurred = (soft[0] - noise).ravel() / (0.38 * contrast)
        for fill in (sharp, blurred):
            np.testing.assert_allclose(fill[d < -4], 1, atol=0.01)
            np.testing.assert_allclose(fill[d > 5], 0, atol=0.01)
            assert 0.35 < fill[np.abs(d) < 0.2].mean() < 0.65
        # In-plane smoothing preserves the total fill and spreads the transition.
        np.testing.assert_allclose(blurred.sum(), sharp.sum(), rtol=1e-5)
        assert (blurred * (1 - blurred)).sum() > (sharp * (1 - sharp)).sum()


def test_replay_and_shape_free_carrier(monkeypatch):
    cases = tilt.scenarios(30)
    for name, views in tilt.scenarios(30).items():
        for (image, _), (expected, _) in zip(views, cases[name], strict=True):
            np.testing.assert_array_equal(image, expected)
    monkeypatch.setattr(tilt, "distance", lambda seed, xyz: np.full(len(xyz), 100.0))
    for views in tilt.scenarios(30).values():
        for (image, _), (carrier, _) in zip(views, cases["carrier"], strict=True):
            np.testing.assert_array_equal(image, carrier)
