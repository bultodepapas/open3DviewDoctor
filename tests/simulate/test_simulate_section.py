"""Slices of the model against shapes whose sections are known."""

from __future__ import annotations

import numpy as np
import pytest

from trasluz.core.volume import Volume
from trasluz.simulate import edges, section
from trasluz.simulate.shapes import ball, box, chiral


def volume(shape=(60, 50, 20), spacing=(1.0, 1.0, 3.0), value=None):
    affine = np.diag([*spacing, 1.0])
    affine[:3, 3] = -(np.array(shape) - 1) / 2 * spacing
    v = Volume(np.zeros(shape, dtype=np.float32), affine)
    if value is None:
        return v
    index = np.stack(np.meshgrid(*map(np.arange, shape), indexing="ij"), axis=-1)
    return v.with_data(value(v.index_to_patient(index)).astype(np.float32))


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_a_ball_is_cut_in_a_circle_of_the_right_size(axis):
    v, mesh = volume(), ball((2, -3, 1), 12)
    plane = section.plane_of(v, axis, v.shape[axis] // 2 + 1)
    rim = section.rim(mesh, plane)
    p = plane.place(rim.spots)
    height = p[0, axis] - np.array([2, -3, 1])[axis]
    flat = np.delete(p - [2, -3, 1], axis, axis=1)
    assert np.linalg.norm(flat, axis=1) == pytest.approx(np.sqrt(144 - height**2), abs=0.06)
    # The normals point out of the ball, whichever way the plane's axes turn.
    ahead = plane.place(rim.spots + 0.5 * rim.outward / plane.pitch)
    assert (np.linalg.norm(ahead - [2, -3, 1], axis=1) > np.linalg.norm(p - [2, -3, 1], axis=1)).all()


def test_the_filled_section_and_the_coverage_of_a_thick_slice():
    v = volume()
    mesh = box((0, 0, 0), (20, 10, 7.5))  # from -3.75 to 3.75
    # Slice centres lie at -1.5 and 1.5, 4.5 ... mm: the next one spans 3 to 6 mm.
    at = v.patient_to_index(np.array([0, 0, 4.5]))[2]
    plane = section.plane_of(v, 2, round(at))
    assert not section.filled(mesh, plane).any()
    share = section.coverage(mesh, plane, layers=40)
    assert share.max() == pytest.approx(0.25, abs=0.03)
    inside = section.plane_of(v, 2, round(at) - 1)
    assert section.filled(mesh, inside).sum() == 20 * 10


def test_an_edge_is_found_where_it_was_drawn():
    """The model is 0.6 mm too small everywhere; the picture says so, to a tenth of a mm."""
    image = volume(value=lambda p: 100 / (1 + np.exp((np.linalg.norm(p, axis=-1) - 12.6) / 0.3)))
    plane = section.plane_of(image, 2, 10)
    rim = section.rim(ball((0, 0, 0), 12), plane)
    found = edges.edges_near(plane.image, plane.pitch, rim, 3.0)
    n = edges.numbers(found, edges.by_chance(plane.image, plane.pitch, rim, 3.0))
    assert n["edge_found_pct"] > 99 and n["edge_bias_mm"] == pytest.approx(0.6, abs=0.1)
    assert (found.strength < 0).all()
    assert not edges.edges_near(plane.image, plane.pitch, rim, 3.0, rises=1).found.any()
    aside = edges.moved(rim, (0.8, -0.5), plane.pitch)
    shift = edges.shift_of(edges.edges_near(plane.image, plane.pitch, aside, 3.0), aside)
    assert shift == pytest.approx([-0.8, 0.5], abs=0.15)


def test_a_flat_picture_has_no_edge():
    rng = np.random.default_rng(0)
    image = rng.normal(size=(60, 50))
    plane = section.plane_of(volume(), 2, 10)
    rim = section.rim(ball((0, 0, 0), 12), plane)
    n = edges.numbers(
        edges.edges_near(image, plane.pitch, rim, 3.0), edges.by_chance(image, plane.pitch, rim, 3.0)
    )
    # Noise has steep places too. What tells them apart is that a contour elsewhere finds as many.
    assert n["edge_mean_mm"] == pytest.approx(n["edge_mean_by_chance_mm"], rel=0.25)


def test_the_chiral_block_keeps_its_hand_in_a_slice():
    """Its short arm points to the patient's left. In a plane whose columns run to the left, it is on
    the side of the high columns."""
    v = volume()
    plane = section.plane_of(v, 1, 25)
    held = section.filled(chiral((0, 0, 0)), plane)
    # Plane axes: rows are x (towards the left), columns z (towards the head).
    head = held[:, v.shape[2] // 2 + 4]
    foot = held[:, v.shape[2] // 2 - 5]
    x = v.index_to_patient(np.column_stack([np.arange(60), np.zeros(60), np.zeros(60)]))[:, 0]
    assert x[head].max() > 15 and x[head].min() == pytest.approx(x[foot].min())
    assert x[foot].max() < 8
