"""Synthetic geometry checks for the alternate spine pipeline."""

import numpy as np
import pytest
from surface import anchor, build_field, iso, support

from trasluz.core.volume import Volume
from trasluz.mesh.surface import mesh_stats
from trasluz.mesh.voxelise import revoxelise
from trasluz.verify.image_edges import blur


@pytest.mark.parametrize("sign", [-1, 1])
def test_cropped_asymmetric_mask_recovers_orientation_and_voxel_centres(sign):
    # Swap two axes and optionally reverse a third. The small boss singles out one end.
    affine = np.array([[0, 0.5, 0, 35], [1, 0, 0, -23], [0, 0, -2 * sign, 70], [0, 0, 0, 1]])
    data = np.zeros((31, 29, 23), dtype=bool)
    data[10:20, 5:19, 9:17] = True
    data[20:25, 7:12, 10:14] = True
    grid = Volume(data, affine)
    assert np.sign(grid.determinant) == sign
    origin = np.array([6, 2, 5])
    field = data[6:28, 2:23, 5:20].astype(np.float32) - 0.5
    raw = iso(field, grid, origin, passes=0)
    stats = mesh_stats(raw)
    assert stats.watertight and stats.signed_volume_mm3 > 0
    np.testing.assert_array_equal(revoxelise(raw, grid), data)
    # Bounds come directly from the above affine and the half-voxel crossings.
    assert raw.points[:, 0].min() == pytest.approx(35 + 4.5 * 0.5)
    assert raw.points[:, 1].max() == pytest.approx(-23 + 24.5)
    assert raw.points[:, 2].min() == pytest.approx(70 - 2 * sign * (16.5 if sign > 0 else 8.5))
    smoothed = iso(field, grid, origin, passes=4)
    assert np.linalg.norm(smoothed.points - raw.points, axis=1).max() <= 0.32 + 1e-10


def test_support_measures_mm_along_the_thick_axis_and_flags_outside_any_axis():
    affine = np.array([[0, -4, 0, 31], [0, 0, 0.5, -2], [1, 0, 0, 0], [0, 0, 0, 1]])
    source = Volume(np.zeros((10, 7, 13)), affine)
    indices = [
        [2, 1, 8],  # on a slice
        [2, 1.125, 8],  # precisely 0.5 mm from its centre
        [2, 1.25, 8],  # between slices
        [2, 1.9, 8],  # near the next centre
        [2, -0.1, 8],  # outside, despite proximity to a slice
        [9.5, 2, 8],
        [0, 6, 12],
        [0, 6, 13],
    ]
    result = support(source, source.index_to_patient(indices))
    np.testing.assert_array_equal(result, [0, 0, 1, 0, 2, 2, 0, 2])


def test_disagreement_rejects_companion_but_registered_match_can_contribute():
    labels = np.zeros((40, 30, 24), np.uint8)
    labels[8:17, 9:21, 6:18] = 41
    native = Volume(labels, np.eye(4))
    other = native.with_data(np.roll(labels, 10, axis=0))
    expected, origin, _ = build_field(native, None, np.eye(4), 41, 0.6, 0)
    field, lo, info = build_field(native, other, np.eye(4), 41, 0.6, 0.4)
    assert info["overlap_dice"] == 0
    assert not info["blended"] and info["extra_voxels"] == 0
    np.testing.assert_array_equal(lo, origin)
    np.testing.assert_array_equal(field, expected)
    transform = np.eye(4)
    transform[0, 3] = 10
    aligned, _, info = build_field(native, other, transform, 41, 0.6, 0.4)
    assert info["blended"] and info["overlap_dice"] == 1
    np.testing.assert_allclose(aligned, expected)


def test_perfect_overlap_in_a_tiny_crop_does_not_enable_fusion():
    labels = np.zeros((32, 23, 26), np.uint8)
    labels[10:22, 6:17, 7:19] = 41
    native = Volume(labels, np.eye(4))
    crop = Volume(labels[:12], np.eye(4))
    _, _, info = build_field(native, crop, np.eye(4), 41, 0.75, 0.5)
    assert info["overlap_dice"] == 1
    assert not info["blended"]


def test_departure_from_a_clipped_flank_requires_companion_evidence():
    labels = np.zeros((24, 28, 22), np.uint8)
    labels[:9, 7:19, 8:15] = 41
    native = Volume(labels, np.eye(4))
    # The second grid starts 6 mm earlier. It adds 4 mm to the same object.
    wider = np.zeros((30, 28, 22), np.uint8)
    wider[2:15, 7:19, 8:15] = 41
    affine = np.eye(4)
    affine[0, 3] = -6
    companion = Volume(wider, affine)
    for other, extension in ((None, 0), (companion, 4)):
        field, origin, info = build_field(native, other, np.eye(4), 41, 0.6, 0.4)
        assert info["extra_voxels"] == extension * 12 * 7
        surface = iso(field, native, origin, passes=0)
        assert surface.points[:, 0].min() == pytest.approx(-extension - 0.5, abs=0.15)
        flags = support(native, surface.points)
        assert np.all(flags[surface.points[:, 0] < 0] == 2)


def test_anchor_respects_displacement_limit_and_ignores_flat_image():
    x, y, z = np.indices((36, 32, 25))
    sphere = (x - 17) ** 2 + (y - 15) ** 2 + (z - 12) ** 2
    flat = Volume(np.full(x.shape, 7.0, np.float32), np.eye(4))
    mesh = iso((8.25**2 - sphere).astype(np.float32), flat, np.zeros(3))
    original = mesh.points.copy()
    unchanged = anchor(mesh, [(flat, np.eye(4))], gain=1)
    np.testing.assert_allclose(unchanged.points, original, atol=1e-10)
    shifted = flat.with_data(np.roll(sphere < 8.25**2, 1, axis=1).astype(np.float32))
    fitted = anchor(mesh, [(blur(shifted), np.eye(4))], gain=5)
    np.testing.assert_array_equal(mesh.points, original)
    np.testing.assert_array_equal(fitted.triangles, mesh.triangles)
    displacement = fitted.points - original
    assert 0 < np.linalg.norm(displacement, axis=1).max() <= 0.42 + 1e-10
    np.testing.assert_allclose(np.cross(displacement, mesh.point_normals()), 0, atol=1e-10)
