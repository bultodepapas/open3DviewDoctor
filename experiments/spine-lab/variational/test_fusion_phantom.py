"""Independent saddle geometry and matched acquisition checks on synthetic seeds."""

import fusion_phantom as phantom
import numpy as np
import pytest
from scipy.ndimage import label
from shell_phantom import _VIEWS, _grid


@pytest.mark.parametrize("seed", [101, 102, 103])
def test_saddle_and_unit_gradient(seed):
    axes = np.array([9.1, 7.9, 6.7]) + np.random.default_rng(seed).uniform(-0.35, 0.35, 3)
    # Moving along x enters the surface at the pole, moving along y exits.
    chord = np.array([[-0.4, 0, 1], [0, 0, 1], [0.4, 0, 1], [0, 0.4, 1], [0, -0.4, 1]])
    np.testing.assert_array_equal(np.sign(phantom.distance(seed, chord * axes)), [-1, 0, -1, 1, 1])

    rays = np.random.default_rng(12).normal(size=(512, 3))
    x, y, z = rays.T
    q = x**4 + y**4 + z**4 - 0.88 * x**2 * z**2 + 1.6 * y**2 * (x**2 + z**2)
    points = rays * axes / q[:, None] ** 0.25
    np.testing.assert_allclose(phantom.distance(seed, points), 0, atol=1e-12)
    for scale in (0, 0.5, 0.99, 1.01, 2):
        assert np.all(phantom.distance(seed, points * scale) * (scale - 1) > 0)
    h = 1e-5
    gradient = [
        (phantom.distance(seed, points + step) - phantom.distance(seed, points - step)) / (2 * h)
        for step in h * np.eye(3)
    ]
    np.testing.assert_allclose(np.linalg.norm(gradient, axis=0), 1, atol=1e-6)

    labels, affine = phantom.label_map(seed)
    xyz, expected = _grid((35, 33, 31), (1, 1, 1), (0, 0, 0))
    np.testing.assert_array_equal(affine, expected)
    assert labels.shape == (35, 33, 31) and labels.dtype == np.uint8
    assert label(labels)[1] == 1
    start = labels.ravel() == 1
    d = phantom.distance(seed, xyz)
    assert np.isfinite(d).all() and np.any(start & (d > 0)) and np.any(~start & (d < 0))
    assert np.abs(d[start != (d < 0)]).max() <= 0.57 + 0.31


def test_oblique_grids_and_paired_misregistration():
    cases = phantom.scenarios(101)
    assert tuple(cases) == ("saddle", "artifact", "empty_saddle")
    other = phantom.scenarios(102)
    for i, (shape, spacing, centre, contrast) in enumerate(_VIEWS):
        base, affine = cases["empty_saddle"][i]
        axes = affine[:3, :3]
        assert not np.allclose(axes, other["empty_saddle"][i][1][:3, :3])
        np.testing.assert_allclose(axes.T @ axes, np.diag(np.square(spacing)), atol=1e-12)
        np.testing.assert_allclose(
            affine[:3, 3] + axes @ (np.array(shape) // 2), centre, atol=1e-12
        )
        for views in cases.values():
            image, transform = views[i]
            assert image.dtype == np.float32 and image.shape == shape and np.isfinite(image).all()
            np.testing.assert_array_equal(transform, affine)

        xyz = np.indices(shape).reshape(3, -1).T @ axes.T + affine[:3, 3]
        x, y, z = xyz.T
        gain = (1 + 0.16 * np.cos((x - y) / 6 + i) + 0.09 * np.sin(z / 5)).reshape(shape)
        fill = (cases["saddle"][i][0] - base) / (contrast * gain)
        d = phantom.distance(101, xyz).reshape(shape)
        assert fill[d < -4].mean() > 0.98
        assert fill[d > 5].mean() < 0.01
        assert 0.35 < fill[np.abs(d) < 0.2].mean() < 0.65
        moved = (cases["artifact"][i][0] - base) / (contrast * gain)
        if i == 2:
            # Compare in the common interior beyond the blur kernel's support.
            assert np.max(np.abs(moved - fill)) > 0.5
            np.testing.assert_allclose(moved[:, 6:-4], fill[:, 4:-6], atol=1e-6)
        else:
            np.testing.assert_array_equal(moved, fill)


def test_control_contains_no_surface(monkeypatch):
    before = phantom.scenarios(103)
    monkeypatch.setattr(phantom, "distance", lambda seed, xyz: np.full(len(xyz), np.inf))
    after = phantom.scenarios(103)
    for key in after:
        for (expected, _), (actual, _) in zip(before["empty_saddle"], after[key], strict=True):
            np.testing.assert_array_equal(actual, expected)
