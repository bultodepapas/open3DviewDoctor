"""Operations that mend one fault of a surface and leave the rest: pulling back, filling notches, a
reference held on a short leash, and the form of a bridge."""

from __future__ import annotations

import numpy as np
import pytest
from modeler import infer, meshes, operations, reference, workshop
from modeler_helpers import bumped
from test_modeler_operations import closed, piece_of

from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface
from trasluz.modeler.workspace import Modelling


def given(name, **parameters):
    return operations.check_parameters(name, parameters)


def of_run(run, key, mesh=None):
    """A Piece as the box would hold it."""
    e, m = run.evidence(key), mesh or run.measured(key)
    own = run.measured(key)
    return operations.Piece(
        m.points, m.triangles, own.points, own.triangles, e.mask.data, e.outline.astype(float),
        e.mask.affine, e.pixel_mm, e.scan_ends,
    )  # fmt: skip


# -- pulling back ------------------------------------------------------------------------


def test_the_library_and_the_checks_measure_the_same_distance(run):
    """The library may not import the checks' code, so it has a copy of the rule."""
    e = run.evidence("block")
    piece = of_run(run, "block")
    points = piece.points + np.random.default_rng(0).normal(size=piece.points.shape) * 1.5
    out, deep, _ = operations._against_slices(piece, points)
    added, removed = e.distance_to_evidence(points)
    inside = e.beyond_scan(points) == 0
    assert np.allclose(deep, removed, atol=1e-3)
    # The checks also know the nearest voxel of any slice, which can only make a distance shorter.
    assert (added[inside] <= out[inside] + 1e-3).all()
    assert np.isclose(added[inside], out[inside], atol=1e-3).mean() > 0.9


@pytest.mark.parametrize("height", [2.0, -2.5])
def test_only_what_lies_too_far_is_pulled_back(run, height):
    e, own = run.evidence("block"), run.measured("block")
    k = int(e.slices[len(e.slices) // 2])
    rows = np.argwhere(e.mask.data[:, :, k])
    spot = e.mask.index_to_patient(np.append(rows[rows[:, 0].argmax()], k))
    piece = of_run(run, "block", bumped(own, spot, height, 3.0))
    side = 0 if height > 0 else 1
    was = e.distance_to_evidence(piece.points)[side]
    assert was.max() > 1.5
    name = ("outside", "inside")[side]
    points, triangles = operations.pull_back(piece, **given("pull_back", side=name, limit_px=2.0))
    moved = np.linalg.norm(points - piece.points, axis=1)
    assert e.distance_to_evidence(points)[side].max() <= 0.9 + 0.05
    assert not moved[was <= 0.9 - 0.02].any() and moved.max() <= 2.0 + 1e-9
    assert np.array_equal(triangles, piece.triangles)
    other = ("inside", "outside")[side]
    points, _ = operations.pull_back(piece, **given("pull_back", side=other))
    assert np.array_equal(points, piece.points)


def test_a_faired_surface_that_went_too_far_is_kept_after_pulling_back(run, tmp_path):
    work = Modelling.create(tmp_path / "w", run, {"s1": "block"}, made_by="t", opened_by="t")
    far = {"name": "fair", "parameters": {"steps": 300, "at_slice_px": 0.5, "between": 0.5}}
    v, _ = work.apply("s1", [far])
    before = v.numbers["added_max_px"]
    v, _ = work.apply("s1", [far, {"name": "pull_back", "parameters": {"beyond_px": 0.3}}])
    assert v.numbers["added_max_px"] < before
    assert v.numbers["added_max_px"] <= 0.3 + 0.1  # what lies between two points is a little further


# -- holes and notches --------------------------------------------------------------------


def slab(p):
    """9 mm thick, 41 mm wide, 13 slices high."""
    return (np.abs(p[..., 0]) <= 4) & (np.abs(p[..., 1]) <= 20) & (np.abs(p[..., 2]) <= 24)


def with_hole(piece, radius, height):
    """The rebuilt surface with a round hole through the thin side, around y = 0."""
    field, to_box = operations.rebuilt_field(piece, **given("rebuild"))
    index = np.stack(np.meshgrid(*map(np.arange, field.shape), indexing="ij"), -1)
    mm = piece.to_mm(index @ to_box[:3, :3].T + to_box[:3, 3])
    hole = radius - np.hypot(mm[..., 1], mm[..., 2] - height)
    index, triangles = meshes.surface_of(np.minimum(field, -hole))
    index = index @ to_box[:3, :3].T + to_box[:3, 3]
    piece.points, piece.triangles = piece.oriented(piece.to_mm(index), triangles)
    piece.measured_points, piece.measured_triangles = piece.points, piece.triangles
    return piece


def genus(points, triangles):
    """Holes through one closed surface: Euler's rule."""
    return 1 - (len(points) - len(triangles) / 2) / 2


def test_a_hole_between_two_slices_is_filled_and_nothing_else_moves():
    piece = with_hole(piece_of(slab), 2.0, 0.0)  # halfway between the slices at -2 and 2 mm
    assert genus(piece.points, piece.triangles) == 1
    points, triangles = operations.close_notches(piece, **given("close_notches"))
    assert closed(points, triangles) and genus(points, triangles) == 0
    # The faces lie 4.13 mm from the middle. A ball of 5 mm dips into the hole by 5 - sqrt(25 - 4).
    axis = points[np.hypot(points[:, 1], points[:, 2]) < 1.0]
    dip = 5 - np.sqrt(25 - 2.0**2)
    assert np.abs(axis[:, 0]).min() == pytest.approx(4.13 - dip, abs=0.25)
    d = distance_to_surface(points, TriangleMesh(piece.points, piece.triangles))
    assert d[np.hypot(points[:, 1], points[:, 2]) > 4].max() < 0.25
    assert operations._against_slices(piece, points)[0].max() < 0.6


def test_a_trim_leaves_nothing_of_a_filling_and_says_what_does_it(run):
    """What a live session met: ``trim`` is for what stands out, by more than any filling can."""
    piece = with_hole(piece_of(slab), 2.0, 0.0)
    away = np.full(piece.mask.shape, 10.0)
    ends = np.column_stack([np.full(3, -0.5), np.array(piece.mask.shape) - 0.5])
    piece.room = infer.Room(away, piece.affine, ends)
    way = np.linspace([-4.0, 0, 0], [4.0, 0, 0], 9)
    plug = operations.tube_mesh(way, np.full(9, 2.2), 24)
    with pytest.raises(operations.Refused, match="close_notches"):
        workshop.trim(piece, *plug)


def test_a_notch_that_a_slice_shows_stays_unless_told_otherwise():
    middle = 2.0  # the height of a slice

    def notched(p):
        return slab(p) & ~((np.abs(p[..., 1]) <= 2) & (np.abs(p[..., 2] - middle) < 1))

    piece = piece_of(notched)
    piece.points, piece.triangles = operations.rebuild(piece, **given("rebuild"))
    spot = np.array([[0.0, 0.0, middle]])

    def holds(points, triangles):
        low = points.min(axis=0) - 2
        at = np.rint(spot[0] - low).astype(int)
        shape = tuple(np.ceil(points.max(axis=0) - low).astype(int) + 3)
        return reference._inside(points - (spot[0] - at), triangles, shape)[tuple(at)]

    assert not holds(piece.points, piece.triangles)
    with pytest.raises(operations.Refused, match="show the place open"):
        operations.close_notches(piece, **given("close_notches"))
    made = operations.close_notches(piece, **given("close_notches", on_slices="close"))
    assert closed(*made) and holds(*made)


def test_a_filling_stays_out_of_another_structure():
    piece = with_hole(piece_of(slab), 2.0, 0.0)
    ends = np.column_stack([np.full(3, -0.5), np.array(piece.mask.shape) - 0.5])
    piece.room = infer.Room(np.full(piece.mask.shape, -5.0), piece.affine, ends)
    with pytest.raises(operations.Refused, match="another structure"):
        operations.close_notches(piece, **given("close_notches"))


def test_a_surface_without_a_notch_is_left():
    piece = piece_of(slab)
    piece.points, piece.triangles = operations.rebuild(piece, **given("rebuild"))
    with pytest.raises(operations.Refused, match="no hole or notch"):
        operations.close_notches(piece, **given("close_notches"))


# -- the reference, held back ---------------------------------------------------------------


@pytest.fixture(scope="module")
def egg():
    """An egg and a reference of a smaller one, laid over it but not bent."""
    from test_modeler_reference import SIZE, body, piece_with, surface

    points, triangles = surface(body)
    piece = piece_with(lambda p: body(p, SIZE * [1.1, 1.0, 1.0]), None)
    return piece, points, triangles


def filled(egg, **more):
    piece, points, triangles = egg
    fixed = {"limit": 3.0, "tolerance": 5.0, "step_mm": 1.0}
    field, _ = reference.guided_field(piece, piece.outline, points, triangles, **fixed, **more)
    return field


def test_the_cap_bounds_what_the_reference_changes(egg):
    alone, free = filled(egg, share=0.0), filled(egg, share=1.0)
    most = np.abs(free - alone).max()
    assert most > 0.4
    held = filled(egg, share=1.0, cap=0.2)
    assert np.abs(held - alone).max() == pytest.approx(0.2)
    assert np.array_equal(np.sign(held - alone), np.sign(free - alone))
    assert np.array_equal(filled(egg, share=1.0, cap=most), free)


def test_a_reference_that_was_bent_says_nothing_there(egg):
    piece, points, _ = egg
    alone, free = filled(egg, share=0.0), filled(egg, share=1.0)
    bent = np.where(points[:, 0] > 0, 10.0, 0.0)  # only its one half had to be bent
    held = filled(egg, share=1.0, bent=bent, bent_mm=1.0)
    x = piece.to_mm(np.argwhere(np.ones(free.shape[:2]))[:, [0, 1, 1]] * [1.0, 1.0, 0.0])[:, 0]
    x = x.reshape(free.shape[:2])
    assert np.abs(free - alone)[x > 6].max() > 0.2
    assert np.allclose(held[x > 6], alone[x > 6], atol=1e-6)
    assert np.allclose(held[x < -6], free[x < -6], atol=1e-6)


# -- bridges ----------------------------------------------------------------------------------


def bent_rod(p):
    """Two rods of 4 mm that lean towards +y as they near the gap in the middle."""
    y, z = p[..., 1], p[..., 2]
    return (np.hypot(p[..., 0], y + 0.5 * np.abs(z)) <= 4) & (np.abs(z) > 7) & (np.abs(z) < 32)


def test_the_width_of_a_bridge_can_be_set():
    piece = piece_of(bent_rod)

    def radius(**more):
        points, triangles = operations.bridge(piece, **given("bridge", **more))
        assert closed(points, triangles)
        ring = points[:24]
        return np.linalg.norm(ring - ring.mean(axis=0), axis=1).mean()

    assert radius(width=0.45) == pytest.approx(radius() / 2)
    assert radius(width=1.2) == pytest.approx(radius() / 0.9 * 1.2)


def test_a_curved_bridge_goes_on_as_the_pieces_were_going():
    piece = piece_of(bent_rod)
    straight, _ = operations.bridge(piece, **given("bridge", width=0.5))
    curved, triangles = operations.bridge(piece, **given("bridge", width=0.5, path="curved"))
    assert closed(curved, triangles)
    rings = [p[: 9 * 24].reshape(9, 24, 3) for p in (straight, curved)]
    line, bent = (r.mean(axis=1) for r in rings)
    assert np.allclose(line[[0, -1]], bent[[0, -1]], atol=1e-6)
    aside = bent[4] - line[4]
    assert aside[1] > 1.0 and aside[1] > 4 * abs(aside[0])  # both rods point towards +y
    # The bound it states: the radius of the thicker end and half a pixel, around the straight line.
    thick = np.linalg.norm(rings[0][0] - line[0], axis=1).max() / 0.5
    assert np.linalg.norm(rings[1] - line[:, None], axis=2).max() <= thick + 0.5 + 0.3


def test_the_quick_search_finds_what_a_comparison_of_all_pairs_finds():
    rng = np.random.default_rng(3)
    cells, stops = rng.uniform(-20, 20, (900, 3)), rng.uniform(-25, 25, (4000, 3))
    over = rng.uniform(0, 3, len(stops))
    every = np.linalg.norm(cells[:, None] - stops[None], axis=2) - over
    least, which = operations._least(cells, stops, over, pairs=500)
    assert np.allclose(least, every.min(axis=1), atol=1e-4)
    assert np.allclose(every[np.arange(len(cells)), which], every.min(axis=1), atol=1e-4)
