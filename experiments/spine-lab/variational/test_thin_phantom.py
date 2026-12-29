"""Synthetic geometry and acquisition checks independent of any reconstruction."""

import numpy as np
import pytest
import thin_phantom as thin
from scipy.ndimage import label
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid


@pytest.mark.parametrize("seed", [71, 72, 73])
def test_notch_crossings_and_distance_scale(seed):
    axes = np.array([9.25, 8.05, 6.9]) + np.random.default_rng(seed).uniform(-0.35, 0.35, 3)
    # A chord bridges the notch. The ridge curves toward positive x.
    chord = [[0, -0.36, 1], [0, 0, 1], [0, 0.36, 1]]
    flank = [[-0.25, 0.625, 0.795], [0.25, 0.625, 0.795]]
    inside = thin.distance(seed, np.array(chord + flank) * axes) < 0
    np.testing.assert_array_equal(inside, [True, False, True, False, True])

    rays = np.random.default_rng(12).normal(size=(512, 3))
    rays /= np.linalg.norm(rays, axis=1)[:, None]
    x, y, z = rays.T
    height = 0.24 - 0.35 * np.exp(-(y**2) / (2 * 0.23**2))
    width = np.exp(-((x - 0.38 * y**2) ** 2) / (2 * 0.21**2))
    points = rays * axes * (1 + height * width * ((1 + z) / 2) ** 2)[:, None]
    np.testing.assert_allclose(thin.distance(seed, points), 0, atol=1e-12)
    for scale in (0, 0.5, 0.99, 1.01, 2):
        assert np.all(thin.distance(seed, scale * points) * (scale - 1) > 0)
    h = 1e-5
    gradient = [
        (thin.distance(seed, points + step) - thin.distance(seed, points - step)) / (2 * h)
        for step in h * np.eye(3)
    ]
    np.testing.assert_allclose(np.linalg.norm(gradient, axis=0), 1, atol=1e-6)

    labels, affine = thin.label_map(seed)
    xyz, expected = _grid((35, 33, 31), (1, 1, 1), (0, 0, 0))
    np.testing.assert_array_equal(affine, expected)
    assert labels.shape == (35, 33, 31) and labels.dtype == np.uint8
    assert label(labels)[1] == 1
    start = labels.ravel() == 1
    d = thin.distance(seed, xyz)
    assert np.isfinite(d).all() and np.any(start & (d > 0)) and np.any(~start & (d < 0))
    assert np.abs(d[start != (d < 0)]).max() <= 0.70 + 0.42


def test_oblique_coverage_and_local_competition():
    cases = thin.scenarios(71)
    assert set(cases) == {"sheet", "twin", "dimming"}
    labels, grid = thin.label_map(71)
    points = np.argwhere(labels) + grid[:3, 3]
    for view, sheet, twin, control in zip(
        _VIEWS, cases["sheet"], cases["twin"], cases["dimming"], strict=True
    ):
        shape, spacing, centre, contrast = view
        background, affine = control
        for image, transform in (sheet, twin, control):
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
        d = thin.distance(71, xyz)
        z = xyz[:, 2]
        signal = (sheet[0] - background).ravel() / contrast
        assert signal[d < -4].min() > 0.8
        assert 0.35 < signal[np.abs(d) < 0.2].mean() < 0.65
        np.testing.assert_allclose(signal[d > 5], 0, atol=0.01)
        extra = (twin[0] - sheet[0]).ravel() / contrast
        assert extra.min() >= 0 and np.all(extra[z < -6] == 0)
        assert extra[(z > 4) & (np.abs(d - 0.7) < 0.25)].mean() > 0.4
        np.testing.assert_allclose(extra[d < -4], 0, atol=0.01)


def test_pair_spacing_gains_and_matched_control(monkeypatch):
    # A plane parallel to each slice isolates the two steps. Place the three
    # samples where the gap reaches its minimum, midpoint and maximum.
    views = tuple(
        ((1, 1, 1), (0.65, 0.65, 3), (0, j * 1.5 * np.pi, 6), view[-1])
        for j, view in zip((-1, 0, 1), _VIEWS, strict=True)
    )
    monkeypatch.setattr(thin, "_VIEWS", views)
    monkeypatch.setattr(thin, "_TILTS", ((0, 0, 0),) * 3)
    original = thin.scenarios(72)
    monkeypatch.setattr(thin, "distance", lambda seed, xyz: xyz[:, 2] - 5.3)
    cases = thin.scenarios(72)
    depths = 0.7 + 3 * np.arange(-7, 8, 2) / 16
    solid = ndtr(-depths / 0.25).mean()
    for i, (gap, gain) in enumerate(zip((0.5, 0.7, 0.9), (1.4, 1.65, 1.2), strict=True)):
        _, _, (_, y, _), contrast = views[i]
        bias = 1 + 0.09 * np.sin(y / 8 + i) + 0.06 * np.cos(12 / 15 - i)
        baseline = cases["dimming"][i][0].item()
        assert baseline == original["dimming"][i][0].item()
        rival = ndtr((depths - gap) / 0.25).mean()
        for key, fill in (("sheet", solid), ("twin", solid + gain * rival)):
            signal = cases[key][i][0].item() - baseline
            assert signal == pytest.approx(contrast * bias * fill, abs=2e-5)
