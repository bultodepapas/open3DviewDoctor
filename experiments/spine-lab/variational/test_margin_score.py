"""Closed-form synthetic contour errors in world coordinates."""

import numpy as np
import pytest
from margin_score import score
from scipy.spatial.transform import Rotation

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh


def box():
    # Every plane strictly between the caps cuts a 6 by 2 rectangle.
    ring = np.array([[1, 2], [7, 2], [7, 4], [1, 4]])
    points = np.vstack([np.column_stack((ring, np.full(4, z))) for z in (-1, 5)])
    faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7)]
    for i in range(4):
        j = (i + 1) % 4
        faces.extend([(i, j, j + 4), (i, j + 4, i + 4)])
    return TriangleMesh(points, faces)


def view():
    return Volume(np.zeros((20, 6, 3)), np.diag([0.5, 1.5, 2, 1]))


def test_box_zero_set_and_displacement():
    mesh = box()

    def field(p):
        return np.max(np.abs(p - [4, 3, 2]) - [3, 1, 3], axis=1)

    assert score(mesh, [view()], field) == pytest.approx(0)
    shifted = TriangleMesh(mesh.points + [0.5, 0, 0], mesh.triangles)
    assert score(shifted, [view()], field) > 0


def test_physical_lengths_and_quadrature_survive_oblique_reindexing():
    mesh, image = box(), view()

    def field(p):
        return (p[:, 0] - 1) ** 2

    # Integral of x² from 0 to 6 on each long edge, plus 2 * 6² on the far edge.
    expected = (2 * 6**3 / 3 + 2 * 6**2) / 16
    assert score(mesh, [image], field) == pytest.approx(expected)
    rotation = Rotation.from_euler("xyz", [31, -27, 8], degrees=True).as_matrix()
    shift = [17, -51, 3]
    moved = TriangleMesh(mesh.points @ rotation.T + shift, mesh.triangles)
    affine = image.affine[:, [1, 0, 2, 3]]
    affine[:3, :3] = rotation @ affine[:3, :3]
    affine[:3, 3] = shift
    tilted = Volume(image.data.swapaxes(0, 1), affine)
    assert score(moved, [tilted], lambda p: field((p - shift) @ rotation)) == pytest.approx(
        expected
    )


def test_each_view_has_equal_weight_and_signs_do_not_cancel():
    affine = np.eye(4)
    affine[2, 3] = 3
    single = Volume(np.zeros((10, 10, 1)), affine)
    # The three-slice view samples z = 0, 2, 4. The other samples only z = 3.
    actual = score(box(), [view(), single], lambda p: p[:, 2] - 3)
    assert actual == pytest.approx(((3 + 1 + 1) / 3 + 0) / 2)


def test_longer_sections_count_more_within_one_view():
    wedge = TriangleMesh([[0, 1, -1], [6, 1, -1], [0, 1, 5]], [[0, 1, 2]])
    # Intersection lengths are 5, 3, 1 at z = 0, 2, 4.
    assert score(wedge, [view()], lambda p: p[:, 2]) == pytest.approx((3 * 2 + 4) / 9)


def test_clip_at_outer_pixel_boundary():
    image = Volume(np.zeros((5, 6, 1)), np.eye(4))
    # The far edge is invisible. Both long edges stop at x = 4.5.
    assert score(box(), [image], lambda p: p[:, 0] - 1) == pytest.approx(3.5**2 / (7 + 2))


def test_empty_views_and_invalid_fields_fail_closed():
    mesh, image = box(), view()
    with pytest.raises(ValueError, match="at least one view"):
        score(mesh, [], lambda p: p[:, 0])
    outside = Volume(np.zeros((1, 1, 1)), np.eye(4))
    with pytest.raises(ValueError, match="No visible contour"):
        score(mesh, [image, outside], lambda p: p[:, 0])
    for invalid in (lambda p: p, lambda p: np.full(len(p), np.nan), lambda p: p[:, 0] * 1j):
        with pytest.raises(ValueError, match="finite field"):
            score(mesh, [image], invalid)
