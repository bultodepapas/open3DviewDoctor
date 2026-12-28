"""Surfaces are seen from the outside: no side of them is drawn as its mirror image."""

import numpy as np
import pytest

from trasluz.mesh import TriangleMesh
from trasluz.simulate.looks import SIDES, _view_of
from trasluz.simulate.spot import _close

#: The side that stands at the left edge for somebody who looks at a person from there.
AT_THE_LEFT = {"front": "R", "back": "L", "left_side": "A", "right_side": "P", "head": "L", "foot": "R"}


@pytest.mark.parametrize("name", SIDES)
def test_a_surface_is_seen_from_the_outside(name):
    corners = np.array([[0, 0, 0], [30, 0, 0], [0, 20, 0], [0, 0, 40.0]])
    mesh = TriangleMesh(corners, np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]))
    view, _ = _view_of([mesh], name, 100)
    for v in (view, _close(view, np.array([3.0, 4, 5]))):
        ray = v.rays()[v.shape[0] // 2, v.shape[1] // 2]
        assert np.cross(v.per_column, v.per_row) @ ray > 0  # to the right, down, into the picture
        assert v.sides()["left"] == AT_THE_LEFT[name]
    spot, _ = v.project(np.array([[3.0, 4, 5]]))
    assert np.allclose(spot, (np.array(v.shape) - 1) / 2, atol=1e-2)


def test_the_end_of_a_shape_is_cut_and_not_only_touched():
    from trasluz.simulate.section import Plane, contours
    from trasluz.simulate.spot import _where_it_is

    corners = np.array([[0, 0, 0], [30, 0, 0], [0, 20, 0], [0, 0, 40.0]])
    mesh = TriangleMesh(corners, np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]))
    plane = Plane(np.zeros((8, 8)), np.diag([1.0, 1, 4, 1]), 4.0)
    touched = contours(mesh, plane, 10.0)
    assert all(np.ptp(line, axis=0).max() < 1e-3 for line in touched)
    (line,) = contours(mesh, plane, _where_it_is(mesh, plane, 10.0))
    assert np.ptp(line, axis=0) == pytest.approx([0.3, 0.2], abs=1e-3)
    assert _where_it_is(mesh, plane, 5.0) == 5.0
