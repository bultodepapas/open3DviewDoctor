"""Synthetic surface and acquisition checks, independent of any reconstruction."""

import numpy as np
import offset_scenes as scenes
import pytest
from scipy.ndimage import label
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid


@pytest.mark.parametrize("seed", [61, 62, 63])
def test_displaced_surface_and_starting_error(seed):
    # Parameterize the surface directly by shifting points on the unit sphere.
    axes = np.array([9.65, 8.15, 6.85]) + np.random.default_rng(seed).uniform(-0.35, 0.35, 3)
    unit = np.random.default_rng(17).normal(size=(512, 3))
    unit /= np.linalg.norm(unit, axis=1)[:, None]
    unit[:, 2] -= 0.24 * np.exp(-(unit[:, 0] ** 2) / 0.18)
    points = unit * axes
    np.testing.assert_allclose(scenes.distance(seed, points), 0, atol=1e-12)
    for scale in (0.25, 0.99, 1.01, 2):
        assert np.all(scenes.distance(seed, scale * points) * (scale - 1) > 0)
    h = 1e-5
    gradient = [
        (scenes.distance(seed, points + step) - scenes.distance(seed, points - step)) / (2 * h)
        for step in h * np.eye(3)
    ]
    np.testing.assert_allclose(np.linalg.norm(gradient, axis=0), 1, atol=1e-6)
    # A horizontal chord lies outside in the middle of the recess.
    chord = np.array([[-0.3, 0, 0.79], [0, 0, 0.79], [0.3, 0, 0.79]]) * axes
    np.testing.assert_array_equal(scenes.distance(seed, chord) < 0, [True, False, True])

    labels, affine = scenes.label_map(seed)
    xyz, expected = _grid((35, 33, 31), (1, 1, 1), (0, 0, 0))
    np.testing.assert_array_equal(affine, expected)
    assert labels.shape == (35, 33, 31) and labels.dtype == np.uint8
    assert label(labels)[1] == 1
    d = scenes.distance(seed, xyz)
    assert np.isfinite(d).all() and d[len(xyz) // 2] < 0
    start = labels.ravel() == 1
    assert np.any(start & (d > 0)) and np.any(~start & (d < 0))
    assert np.abs(d[start != (d < 0)]).max() <= 0.7 + 0.45


def test_oblique_coverage_and_local_shadow():
    cases = scenes.scenarios(61)
    assert set(cases) == {"crest", "shadow", "bias_only"}
    labels, grid = scenes.label_map(61)
    points = np.argwhere(labels) + grid[:3, 3]
    for view, crest, shadow, control in zip(
        _VIEWS, cases["crest"], cases["shadow"], cases["bias_only"], strict=True
    ):
        shape, spacing, centre, contrast = view
        background, affine = control
        for image, transform in (crest, shadow, control):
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
        d = scenes.distance(61, xyz)
        y = xyz[:, 1]
        signal = (crest[0] - background).ravel() / contrast
        assert signal[d < -4].min() > 0.8
        assert 0.35 < signal[np.abs(d) < 0.2].mean() < 0.65
        np.testing.assert_allclose(signal[d > 5], 0, atol=0.01)
        extra = (shadow[0] - crest[0]).ravel() / contrast
        assert extra.min() >= 0 and np.all(extra[y < -5] == 0)
        assert extra[(y > 5) & (np.abs(d - 2.075) < 0.25)].mean() > 0.5
        assert extra[(y > 5) & (np.abs(d) < 0.25)].mean() < 0.15


def test_planar_partial_volume_and_matched_control(monkeypatch):
    # A plane parallel to the central slice makes in-plane smoothing a no-op.
    shape, spacing, _, contrast = _VIEWS[0]
    monkeypatch.setattr(scenes, "_VIEWS", (_VIEWS[0],))
    original = scenes.scenarios(62)
    background, affine = original["bias_only"][0]
    normal = affine[:3, 0] / spacing[0]
    monkeypatch.setattr(scenes, "distance", lambda seed, xyz: xyz @ normal - 0.7)
    planar = scenes.scenarios(62)
    np.testing.assert_array_equal(planar["bias_only"][0][0], background)
    centre = tuple(np.array(shape) // 2)
    depths = spacing[0] * np.arange(-7, 8, 2) / 16 - 0.7
    expected = contrast * 1.08 * ndtr(-depths / 0.25).mean()
    assert planar["crest"][0][0][centre] - background[centre] == pytest.approx(expected, abs=2e-5)

    monkeypatch.setattr(scenes, "distance", lambda seed, xyz: np.full(len(xyz), 100.0))
    for views in scenes.scenarios(62).values():
        np.testing.assert_array_equal(views[0][0], background)
    assert background.std() > 3.5
