"""Synthetic checks of the field, starting errors and acquisition controls."""

import numpy as np
import pytest
from scipy.ndimage import label
from shell_phantom import CONDITIONS, analytic_distance, make_case

SEED = 11


@pytest.fixture(scope="module")
def cases():
    return {condition: make_case(SEED, condition) for condition in CONDITIONS}


def _field(shape, affine):
    indices = np.indices(shape).reshape(3, -1).T
    xyz = indices @ affine[:3, :3].T + affine[:3, 3]
    return analytic_distance(SEED, xyz).reshape(shape).astype(np.float32)


def test_signed_truth_and_perturbed_start(cases):
    labels, affine, _, truth = cases["clean"]
    assert labels.dtype == np.uint8 and truth.dtype == np.float32
    assert np.unique(labels).tolist() == [0, 1] and label(labels)[1] == 1
    np.testing.assert_array_equal(affine[:3, :3], np.eye(3))
    np.testing.assert_array_equal(truth, _field(labels.shape, affine))
    assert truth[tuple(np.array(labels.shape) // 2)] < 0 < truth[0, 0, 0]
    assert np.any((labels == 1) & (truth > 0)) and np.any((labels == 0) & (truth < 0))
    assert np.max(np.abs(truth[labels != (truth < 0)])) <= 0.72 + 0.48
    for other, grid, _, field in cases.values():
        np.testing.assert_array_equal(labels, other)
        np.testing.assert_array_equal(affine, grid)
        np.testing.assert_array_equal(truth, field)


def test_acquisitions_and_controls(cases):
    for i, (axis, sign) in enumerate(((0, 1), (0, -1), (2, 1))):
        clean, affine = cases["clean"][2][i]
        spacing = np.linalg.norm(affine[:3, :3], axis=0)
        assert spacing.argmax() == axis and spacing[axis] > 3 * spacing.min()
        for _, _, views, _ in cases.values():
            image, grid = views[i]
            assert image.dtype == np.float32 and np.isfinite(image).all()
            np.testing.assert_array_equal(affine, grid)
        weak = cases["weak"][2][i][0]
        decoy = cases["decoy"][2][i][0]
        assert np.ptp(cases["flat"][2][i][0]) == 0
        d = _field(clean.shape, affine)
        inside, gap, outside = d < -4, np.abs(d - 1) < 0.2, d > 4
        contrast = sign * (clean[inside].mean() - clean[outside].mean())
        assert 0 < sign * (weak[inside].mean() - weak[outside].mean()) < contrast
        inner_edge = sign * (decoy[inside].mean() - decoy[gap].mean())
        outer_edge = sign * (decoy[outside].mean() - decoy[gap].mean())
        assert outer_edge > inner_edge > 0


def test_axial_slice_integrates_partial_volume(cases):
    clean, affine = cases["clean"][2][2]
    # Subtraction cancels the shared noise and biased background. Along this
    # central line the nearest face is planar and its height is -distance(0).
    contrast = clean - cases["weak"][2][2][0]
    x, y, z = np.array(clean.shape) // 2
    height = -analytic_distance(SEED, np.zeros((1, 3)))[0]
    thickness = affine[2, 2]
    expected = 0.5 + (height - 2 * thickness) / thickness
    assert 0 < expected < 1
    # Allow for the soft edge, slice quadrature and smooth bias along the line.
    assert contrast[x, y, z + 2] / contrast[x, y, z] == pytest.approx(expected, abs=0.02)


def test_offset_is_confined_to_axial_signal(cases):
    clean, offset = cases["clean"][2], cases["offset"][2]
    for i in (0, 1):
        np.testing.assert_array_equal(clean[i][0], offset[i][0])
    image, shifted = clean[2][0], offset[2][0]
    # After undoing the offset, only independent draws of noise remain.
    residual = image[:, :-3] - shifted[:, 3:]
    assert np.mean(residual**2) == pytest.approx(2 * 4**2, rel=0.05)
    assert np.mean(residual**2) < np.mean((image - shifted) ** 2)


def test_seed_replay_and_unknown_condition(cases):
    labels, _, views, _ = make_case(SEED, "clean")
    np.testing.assert_array_equal(labels, cases["clean"][0])
    for (image, _), (expected, _) in zip(views, cases["clean"][2], strict=True):
        np.testing.assert_array_equal(image, expected)
    assert not np.array_equal(labels, make_case(SEED + 1, "flat")[0])
    with pytest.raises(ValueError, match="condition"):
        make_case(SEED, "other")
    with pytest.raises(ValueError, match="world coordinates"):
        analytic_distance(SEED, np.zeros((1, 2)))
