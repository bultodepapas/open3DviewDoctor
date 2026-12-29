"""Check the analytic surface and paired acquisitions without a reconstruction."""

import numpy as np
import pytest
import weak_cases as weak
from scipy.ndimage import label
from shell_phantom import _VIEWS, _grid


@pytest.mark.parametrize("seed", [27, 28, 29])
def test_known_surface_radial_bracket_and_label_error(seed):
    rng = np.random.default_rng(seed)
    axes = np.array([10.2, 8.4, 6.8]) + rng.uniform(-0.4, 0.4, 3)
    directions = rng.normal(size=(256, 3))
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    assert weak.distance(seed, np.zeros((1, 3)))[0] < 0
    assert np.all(weak.distance(seed, 24 * directions) > 0)

    # Invert the warp on the unit sphere, independently of the distance evaluator.
    x, v, w = directions.T
    y = v + 0.30 * x**2
    z = w - 0.18 * x + 0.20 * y**2
    surface = np.column_stack((x, y, z)) * axes
    np.testing.assert_allclose(weak.distance(seed, surface), 0, atol=1e-12)
    h = 1e-5
    gradient = [
        (weak.distance(seed, surface + d) - weak.distance(seed, surface - d)) / (2 * h)
        for d in h * np.eye(3)
    ]
    np.testing.assert_allclose(np.linalg.norm(gradient, axis=0), 1, atol=1e-6)

    labels, affine = weak.label_map(seed)
    xyz, expected = _grid((35, 33, 31), (1, 1, 1), (0, 0, 0))
    np.testing.assert_array_equal(affine, expected)
    assert labels.dtype == np.uint8 and labels.shape == (35, 33, 31)
    assert label(labels)[1] == 1
    start = labels.ravel() == 1
    truth = weak.distance(seed, xyz)
    assert np.any(start & (truth > 0)) and np.any(~start & (truth < 0))
    assert np.max(np.abs(truth[start != (truth < 0)])) <= 1.15


@pytest.mark.parametrize("seed", [27, 28, 29])
def test_tilted_stack_coverage_contrast_and_magnitude(seed):
    cases = weak.scenarios(seed)
    assert set(cases) == {"faint", "coils", "blank"}
    labels, grid = weak.label_map(seed)
    points = np.argwhere(labels) + grid[:3, 3]
    for view, faint, coils, blank in zip(
        _VIEWS, cases["faint"], cases["coils"], cases["blank"], strict=True
    ):
        shape, spacing, centre, contrast = view
        affine = faint[1]
        for pixels, transform in (faint, coils, blank):
            assert pixels.shape == shape and pixels.dtype == np.float32
            assert np.isfinite(pixels).all()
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
        d = weak.distance(seed, xyz)
        step = (faint[0] - blank[0]).ravel() * np.sign(contrast)
        noise_sd = np.diff(blank[0], axis=np.argmin(spacing)).std() / np.sqrt(2)
        assert noise_sd == pytest.approx(4, abs=0.1)
        assert 2 < step[d < -3].mean() / noise_sd < 3
        np.testing.assert_allclose(step[d > 4], 0, atol=0.01)
        assert 0.35 < step[np.abs(d) < 0.2].mean() / step[d < -3].mean() < 0.65

        # Seven orthogonal real noise components accompany the shared signal axis.
        assert np.all(coils[0] >= np.abs(faint[0]))
        energy = (coils[0] ** 2 - faint[0] ** 2) / 4**2
        assert energy.mean() == pytest.approx(7, abs=0.12)
        assert energy.var() == pytest.approx(14, abs=0.75)


def test_replay_and_shape_free_control(monkeypatch):
    cases = weak.scenarios(28)
    for name, views in weak.scenarios(28).items():
        for (image, _), (expected, _) in zip(views, cases[name], strict=True):
            np.testing.assert_array_equal(image, expected)
    monkeypatch.setattr(weak, "distance", lambda seed, xyz: np.full(len(xyz), 100.0))
    empty = weak.scenarios(28)
    for (blank, _), (again, _), (faint, _) in zip(
        cases["blank"], empty["blank"], empty["faint"], strict=True
    ):
        np.testing.assert_array_equal(blank, again)
        np.testing.assert_array_equal(blank, faint)
