"""Synthetic geometry and acquisition checks independent of any reconstruction."""

import band_cases as band
import numpy as np
import pytest
from scipy.ndimage import label
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid


@pytest.mark.parametrize("seed", [33, 34, 35])
def test_radial_surface_and_label_error(seed):
    # Evaluate the radial profile directly in spherical coordinates.
    axes = np.array([8.9, 8.1, 6.8]) + np.random.default_rng(seed).uniform(-0.4, 0.4, 3)
    longitude, latitude = np.meshgrid(np.arange(40) * np.pi / 20, np.linspace(-1.5, 1.5, 11))
    u, v = longitude.ravel(), latitude.ravel()
    rays = np.column_stack((np.cos(u) * np.cos(v), np.sin(u) * np.cos(v), np.sin(v)))
    radius = 1 / (1 - 0.11 * np.cos(5 * u) * np.cos(v) ** 5)
    points = axes * rays * radius[:, None]
    np.testing.assert_allclose(band.distance(seed, points), 0, atol=1e-12)
    assert np.all(band.distance(seed, 0.99 * points) < 0)
    assert np.all(band.distance(seed, 1.01 * points) > 0)
    h = 1e-5
    gradient = [
        (band.distance(seed, points + step) - band.distance(seed, points - step)) / (2 * h)
        for step in h * np.eye(3)
    ]
    np.testing.assert_allclose(np.linalg.norm(gradient, axis=0), 1, atol=1e-6)

    labels, affine = band.label_map(seed)
    xyz, expected = _grid((35, 33, 31), (1, 1, 1), (0, 0, 0))
    np.testing.assert_array_equal(affine, expected)
    assert labels.shape == (35, 33, 31) and labels.dtype == np.uint8
    assert label(labels)[1] == 1
    start = labels.ravel() == 1
    d = band.distance(seed, xyz)
    assert np.isfinite(d).all() and d[len(xyz) // 2] < 0
    assert np.any(start & (d > 0)) and np.any(~start & (d < 0))
    assert np.abs(d[start != (d < 0)]).max() <= 1.1 * (0.7 + 0.45)


def test_angled_views_and_opposite_band():
    cases = band.scenarios(33)
    assert set(cases) == {"rim", "fuzzy", "drift_only"}
    labels, grid = band.label_map(33)
    points = np.argwhere(labels) + grid[:3, 3]
    for view, rim, fuzzy, control in zip(
        _VIEWS, cases["rim"], cases["fuzzy"], cases["drift_only"], strict=True
    ):
        shape, spacing, centre, contrast = view
        background, affine = control
        for image, transform in (rim, fuzzy, control):
            assert image.shape == shape and image.dtype == np.float32 and np.isfinite(image).all()
            np.testing.assert_array_equal(transform, affine)
        axes = affine[:3, :3]
        np.testing.assert_allclose(axes.T @ axes, np.diag(np.square(spacing)), atol=1e-12)
        assert np.linalg.det(axes) > 0 and np.all(axes[:, np.argmax(spacing)] != 0)
        np.testing.assert_allclose(
            affine[:3, 3] + axes @ (np.array(shape) // 2), centre, atol=1e-12
        )
        ijk = (points - affine[:3, 3]) @ np.linalg.inv(axes).T
        assert np.all(ijk > 1) and np.all(ijk < np.array(shape) - 2)

        xyz = np.indices(shape).reshape(3, -1).T @ axes.T + affine[:3, 3]
        d = band.distance(33, xyz)
        profile = (rim[0] - background).ravel() / contrast
        smooth = (fuzzy[0] - background).ravel() / contrast
        for signal in (profile, smooth):
            assert signal[d < -4].min() > 0.8
            np.testing.assert_allclose(signal[d > 5], 0, atol=0.01)
        assert profile[(d > 0.5) & (d < 1.0)].mean() < -0.15
        assert smooth.min() >= 0 and 0.35 < smooth[np.abs(d) < 0.2].mean() < 0.65


def test_planar_band_entrance_and_partial_volume(monkeypatch):
    # For a boundary parallel to a slice, in-plane smoothing leaves the
    # profile unchanged. Read the centre voxel with the entrance at d = 0.
    shape, spacing, _, contrast = _VIEWS[0]
    monkeypatch.setattr(band, "_VIEWS", (_VIEWS[0],))
    _, affine = band.scenarios(34)["rim"][0]
    normal = affine[:3, 0] / spacing[0]
    monkeypatch.setattr(band, "distance", lambda seed, xyz: xyz @ normal)
    cases = band.scenarios(34)
    centre = tuple(np.array(shape) // 2)
    baseline = cases["drift_only"][0][0][centre]
    gain = 1.07 * contrast
    depths = spacing[0] * np.arange(-7, 8, 2) / 16
    band_fill = (ndtr((1.25 - depths) / 0.25) - ndtr(-depths / 0.25)).mean()
    for name, fraction in (("fuzzy", 0.5), ("rim", 0.5 - 0.85 * band_fill)):
        signal = cases[name][0][0][centre] - baseline
        assert signal == pytest.approx(gain * fraction, abs=2e-5)


def test_replay_and_shape_free_drift(monkeypatch):
    cases = band.scenarios(35)
    for name, views in band.scenarios(35).items():
        for (image, _), (expected, _) in zip(views, cases[name], strict=True):
            np.testing.assert_array_equal(image, expected)
    monkeypatch.setattr(band, "distance", lambda seed, xyz: np.full(len(xyz), 100.0))
    for views in band.scenarios(35).values():
        for (image, _), (background, _) in zip(views, cases["drift_only"], strict=True):
            assert background.std() > 4
            np.testing.assert_array_equal(image, background)
