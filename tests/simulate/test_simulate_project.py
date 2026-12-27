"""Projections against shadows that follow from a formula. Left and right are checked in each."""

from __future__ import annotations

import numpy as np
import pytest
from scipy import ndimage

from trasluz.core.volume import Volume
from trasluz.simulate import project
from trasluz.simulate.shapes import ball, box, chiral


@pytest.mark.parametrize("name", sorted(project.STANDARD))
def test_the_shadow_of_a_ball_is_its_chord(name):
    view = project.standard_view(name, (5, -8, 3), (90, 100), 0.5)
    centre, radius = np.array([9.0, -4.0, 8.0]), 14.0
    found = project.thickness(ball(centre, radius, 90), view)
    rays = view.rays()
    unit = rays / np.linalg.norm(rays, axis=2, keepdims=True)
    to = centre - view.source
    away = np.linalg.norm(to - (unit @ to)[..., None] * unit, axis=2)
    chord = 2 * np.sqrt(np.maximum(radius**2 - away**2, 0))
    assert np.abs(found - chord)[np.abs(away - radius) > 0.5].max() < 0.06
    assert found[away > radius].max() == 0


def test_a_box_far_from_the_source_casts_its_own_size():
    view = project.standard_view("front", (0, 0, 0), (60, 80), 1.0, parallel=True)
    found = project.thickness(box((0, 0, 0), (20, 13, 30)), view)
    assert found.max() == pytest.approx(13, abs=1e-3) and (found > 1).sum() == 20 * 30


def test_near_parts_are_shown_larger():
    view = project.standard_view(
        "front", (0, 0, 0), (400, 400), 1.0, source_to_detector_mm=1000, centre_to_detector_mm=200
    )
    found = project.thickness(box((0, 0, 0), (100, 0.1, 100)), view)
    assert (found > 0).any(axis=0).sum() == pytest.approx(100 * 1000 / 800, abs=1)


#: Where the arm to the patient's left and the arm to the back must be seen.
SIDES = {
    "front": ("right", None), "back": ("right", None),
    "left_side": (None, "right"), "right_side": (None, "right"),
}  # fmt: skip


@pytest.mark.parametrize("name", sorted(project.STANDARD))
def test_left_and_right_come_out_the_right_way_round(name):
    view = project.standard_view(name, (0, 0, 0), (120, 120), 1.0)
    found = project.thickness(chiral((0, 0, 0)), view) > 0
    rows, columns = np.nonzero(found)
    to_left, _ = SIDES[name]
    upper, lower = columns[rows < 55], columns[rows > 65]
    if to_left:
        assert upper.max() - 59.5 > 20 > 59.5 - upper.min()  # the arm at the top, on the right
        assert view.sides() == {"left": "R", "right": "L", "top": "S", "bottom": "I"}
    else:
        assert lower.max() - 59.5 > 15 > 59.5 - lower.min()
        assert view.sides() == {"left": "A", "right": "P", "top": "S", "bottom": "I"}


def test_a_ct_and_a_mesh_of_the_same_block_give_the_same_picture():
    shape, spacing = (70, 60, 50), np.array([1.0, 1.0, 1.0])
    affine = np.diag([*spacing, 1.0])
    affine[:3, 3] = -(np.array(shape) - 1) / 2 * spacing
    index = np.stack(np.meshgrid(*map(np.arange, shape), indexing="ij"), axis=-1)
    p = index * spacing + affine[:3, 3]
    inside = (np.abs(p[..., 0] - 6) <= 10) & (np.abs(p[..., 1]) <= 8) & (np.abs(p[..., 2]) <= 14.01)
    ct = Volume(np.where(inside, 0, -1000).astype(np.int16), affine)
    view = project.standard_view("front", (0, 0, 0), (60, 80), 1.0)
    a = project.attenuation(ct, view) / project.WATER_PER_MM
    b = project.thickness(box((6, 0, 0), (20, 16, 28)), view)
    core = ndimage.binary_erosion(b > 15.5, iterations=2)
    assert core.sum() > 400 and np.abs(a - b)[core].max() < 1.6
    assert np.corrcoef(a.ravel(), b.ravel())[0, 1] > 0.98


def test_a_turned_body_and_a_turned_machine_are_the_same():
    from trasluz.mesh import TriangleMesh

    view = project.standard_view("front", (0, 0, 0), (100, 100), 1.0)
    turn, _ = np.linalg.qr(np.array([[1, 0.1, 0], [-0.1, 1, 0.2], [0, -0.2, 1.0]]))
    turn *= np.sign(np.diag(turn))
    if np.linalg.det(turn) < 0:
        turn[:, 0] *= -1
    about, shift = np.array([3.0, 1, 2]), np.array([4.0, -5, 6])
    mesh = chiral((0, 0, 0))
    body = TriangleMesh((mesh.points - about) @ turn.T + about + shift, mesh.triangles)
    a = project.thickness(body, view)
    b = project.thickness(mesh, view.moved(turn, about, shift))
    assert np.abs(a - b).max() < 1e-6


def test_the_first_surface_a_ray_meets():
    mesh = box((0, 0, 0), (20, 20, 20))
    view = project.standard_view("front", (0, 0, 0), (40, 40), 1.0)
    which, share = project.nearest(mesh, view)
    at = view.source + share[20, 20] * view.rays()[20, 20]
    assert which[20, 20] >= 0 and at[1] == pytest.approx(-10) and which[0, 0] == -1
