"""Synthetic truth contours, missing sections and analytic distances in world mm."""

import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from section_target import _nearest, prepare, score

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh


def view():
    # Outer pixel corners span [0, 6] × [0, 8] mm. Planes are z = 0, 2, 4.
    affine = np.diag([0.5, 2, 2, 1])
    affine[:2, 3] = [0.25, 1]
    return Volume(np.zeros((12, 4, 3)), affine)


def strip(x, top=5):
    points = [[x, -1, -1], [x, 9, -1], [x, 9, top], [x, -1, top]]
    return TriangleMesh(points, [[0, 1, 2], [2, 3, 0]])


def test_reuse_and_missing_component():
    def field(p):
        return p[:, 0] - 1

    reference = prepare([view()], field)
    assert reference.score(strip(1)) == pytest.approx(0)
    assert reference.score(strip(3)) == pytest.approx(2)
    assert reference.score(strip(3)) == score(strip(3), [view()], field)
    # The prediction covers one complete component and misses the other by 4 mm.
    assert score(strip(1), [view()], lambda p: abs(p[:, 0] - 3) - 2) == pytest.approx(2)


def test_physical_lengths_and_unequal_plane_counts():
    def field(p):
        x, y, z = p.T
        return np.where(z == 0, x - 2, y - 7)

    image = view()
    single = Volume(image.data[:, :, :1], image.affine)
    # At z=0 the integral is 8*1. On each other plane, integrate |x-1| from 0 to 6.
    expected = (8 + 2 * (1 + 25) / 2) / (8 + 2 * 6)
    assert score(strip(1), [image], field) == pytest.approx(expected)
    assert score(strip(1), [image, single], field) == pytest.approx((expected + 1) / 2)


def test_penalty_per_missing_prediction_and_no_weight_without_truth():
    def field(p):
        return p[:, 0] - 1

    # A missed plane costs the full diagonal of this 6 × 8 image.
    assert score(strip(1, top=3), [view()], field) == pytest.approx(10 / 3)
    assert score(strip(-1), [view()], field) == pytest.approx(10)
    assert score(strip(1), [view()], lambda p: field(p) + p[:, 2]) == pytest.approx(0)


def test_distances_survive_oblique_reindexing():
    mesh, image = strip(1), view()
    rotation = Rotation.from_euler("xyz", [19, 22, -43], degrees=True).as_matrix()
    shift = np.array([53, 4, -17])
    moved = TriangleMesh(mesh.points @ rotation.T + shift, mesh.triangles)
    affine = image.affine[:, [1, 0, 2, 3]]
    affine[:3] = rotation @ affine[:3]
    affine[:3, 3] += shift
    tilted = Volume(image.data.swapaxes(0, 1), affine)
    assert score(moved, [tilted], lambda p: (p - shift) @ rotation[:, 0] - 4) == pytest.approx(3)


def test_curved_contour_to_inscribed_polygon():
    theta = np.arange(128) * (2 * np.pi / 128)
    ring = np.column_stack((3 + np.cos(theta), 4 + np.sin(theta)))
    points = np.vstack([np.column_stack((ring, np.full(len(ring), z))) for z in (-1, 5)])
    faces = []
    for i in range(len(ring)):
        j = (i + 1) % len(ring)
        faces.extend([(i, j, j + len(ring)), (i, i + len(ring), j + len(ring))])

    def field(p):
        return np.linalg.norm(p[:, :2] - [3, 4], axis=1) - 2

    # Concentric circles are 1 mm apart, up to grid and polygon approximation.
    assert score(TriangleMesh(points, faces), [view()], field) == pytest.approx(1, abs=0.005)


def test_nearest_includes_long_segments_with_distant_midpoints():
    small = [[[x, 0, 0], [x, 1, 0]] for x in range(1, 12)]
    lines = np.array([*small, [[0, 0, 0], [0, 50, 0]]], dtype=float)
    distances = _nearest(np.array([[0, 0.1, 0], [0, 52, 0], [1.5, -1, 0]]), lines)
    np.testing.assert_allclose(distances, [0, 2, np.hypot(0.5, 1)], atol=1e-12)


def test_reject_missing_truth_and_invalid_fields():
    with pytest.raises(ValueError, match="at least one view"):
        prepare([], lambda p: p[:, 0])
    with pytest.raises(ValueError, match="No visible truth"):
        prepare([view()], lambda p: p[:, 0] + 1)
    for invalid in (lambda p: p, lambda p: np.full(len(p), np.nan), lambda p: p[:, 0] * 1j):
        with pytest.raises(ValueError, match="finite field"):
            prepare([view()], invalid)
