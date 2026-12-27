"""Gate 5: it must pass a faithful mesh and fail a damaged one."""

import numpy as np
import pytest

from trasluz import phantoms as ph
from trasluz.core.gates import Outcome
from trasluz.mesh import TriangleMesh, build_meshes
from trasluz.verify.roundtrip import (
    RoundTripLimits,
    check_roundtrip,
    distance_to_surface,
    mask_surface,
    revoxelise,
    surface_deviation,
    surface_samples,
    weighted_percentile,
)

OBLIQUE = ph.rotation_xyz(20, -15, 30)
GRIDS = {
    "isotropic": {"spacing": (1.0, 1.0, 1.0)},
    "thick_slices": {"spacing": (0.6, 0.6, 5.0)},
    "oblique": {"spacing": (0.8, 0.8, 1.5), "direction": OBLIQUE},
    "negative_determinant": {"spacing": (0.8, 0.8, 1.5), "reversed_axes": (2,)},
    "gantry_tilt": {"spacing": (0.8, 0.8, 1.5), "gantry_tilt_deg": 15.0},
}
all_grids = pytest.mark.parametrize("grid", GRIDS.values(), ids=GRIDS.keys())


def _failed(result) -> set[str]:
    return {g.check for g in result.gates if g.outcome is Outcome.FAIL}


@all_grids
@pytest.mark.parametrize("make", [ph.sphere, ph.cube, ph.nested_shells, ph.chiral_block])
def test_reference_mesh_reproduces_the_mask_exactly(make, grid):
    p = make(**grid)
    for key, m in build_meshes(p.labels, p.table).meshes.items():
        assert np.array_equal(revoxelise(m.reference, p.labels), p.mask(key).data)
        r = check_roundtrip(m.reference, p.labels, m.structure.label, key)
        assert r.passed and r.facts.watertight
        assert r.facts.volume_change_pct == pytest.approx(0, abs=1e-6)
        assert r.deviation.max_mm < 1e-9 and r.deviation.max_voxels < 1e-9
        assert all(g.gate == 5 and g.kind == "hard" and g.structure == key for g in r.gates)


@all_grids
@pytest.mark.parametrize("make", [ph.sphere, ph.cube, ph.chiral_block])
def test_display_mesh_passes_at_the_starting_limits(make, grid):
    p = make(**grid)
    for m in build_meshes(p.labels, p.table).meshes.values():
        r = check_roundtrip(m.display, p.labels, m.structure.label)
        assert r.passed, [g for g in r.gates if g.outcome is Outcome.FAIL]


@all_grids
def test_a_known_shift_is_measured_in_mm_and_in_voxels(grid):
    # Moving a cube aligned with the grid by d along one grid axis moves two faces by d.
    p = ph.cube(24.0, axes=grid.get("direction"), **grid)
    mesh = build_meshes(p.labels, p.table).meshes["cube"].reference
    for axis in range(3):
        for voxels in (0.4, 1.5):
            step = p.labels.affine[:3, axis] * voxels
            d = surface_deviation(TriangleMesh(mesh.points + step, mesh.triangles), p.labels)
            assert d.max_voxels == pytest.approx(voxels, abs=1e-6)
            if "gantry_tilt_deg" not in grid:  # there the grid axes are not perpendicular
                assert d.max_mm == pytest.approx(voxels * p.labels.spacing[axis], abs=1e-6)


def test_shrunk_mesh_fails():
    p = ph.sphere(20)
    m = build_meshes(p.labels, p.table).meshes["sphere"].reference
    # One percent smaller in each direction is three percent in volume.
    small = check_roundtrip(TriangleMesh(m.points * 0.99, m.triangles), p.labels, 1)
    assert not small.passed and _failed(small) == {"mesh_volume_change"}
    assert small.facts.volume_change_pct == pytest.approx(100 * (0.99**3 - 1), abs=1e-6)
    smaller = check_roundtrip(TriangleMesh(m.points * 0.85, m.triangles), p.labels, 1)
    assert {"mesh_volume_change", "mesh_deviation_p95", "mesh_deviation_max"} <= _failed(smaller)


def test_over_smoothed_mesh_fails():
    p = ph.cube(20.0)
    mesh = build_meshes(p.labels, p.table).meshes["cube"].reference
    t, points = mesh.triangles, mesh.points
    start, end = t.ravel(), np.roll(t, -1, axis=1).ravel()
    degree = np.bincount(start, minlength=len(points))[:, None]
    for _ in range(200):  # unbounded Laplacian smoothing
        total = np.stack([np.bincount(start, points[end, c], len(points)) for c in range(3)], 1)
        points = total / degree
    r = check_roundtrip(TriangleMesh(points, t), p.labels, 1)
    assert not r.passed
    assert {"mesh_volume_change", "mesh_deviation_max"} <= _failed(r)


def test_one_displaced_point_is_caught_by_the_maximum_only():
    p = ph.sphere(20)
    m = build_meshes(p.labels, p.table).meshes["sphere"].reference
    points = m.points.copy()
    tip = points[:, 2].argmax()
    points[tip, 2] += 3.0
    assert _failed(check_roundtrip(TriangleMesh(points, m.triangles), p.labels, 1)) == {
        "mesh_deviation_max"
    }


def test_open_inverted_empty_and_mirrored_meshes_fail():
    p = ph.chiral_block()
    m = build_meshes(p.labels, p.table).meshes["block"].reference
    label = p.table.by_key("block").label
    opened = check_roundtrip(TriangleMesh(m.points, m.triangles[1:]), p.labels, label)
    assert "mesh_watertight" in _failed(opened)
    inverted = check_roundtrip(TriangleMesh(m.points, m.triangles[:, ::-1]), p.labels, label)
    assert "mesh_faces_outward" in _failed(inverted)
    empty = check_roundtrip(TriangleMesh(np.zeros((0, 3)), np.zeros((0, 3), int)), p.labels, label)
    assert not empty.passed and empty.facts.deviation_max_mm is None
    # Mirrored with its winding repaired: closed, outward and of equal volume, yet wrong.
    mirrored = TriangleMesh(m.points * [-1, 1, 1], m.triangles[:, ::-1])
    r = check_roundtrip(mirrored, p.labels, label)
    assert _failed(r) == {"mesh_deviation_max"} or "mesh_deviation_p95" in _failed(r)
    assert "mesh_deviation_max" in _failed(r)


def test_unchecked_self_intersection_is_stated():
    p = ph.sphere(5)
    r = check_roundtrip(build_meshes(p.labels, p.table).meshes["sphere"].reference, p.labels, 1)
    (gate,) = [g for g in r.gates if g.check == "mesh_self_intersection"]
    assert gate.outcome is Outcome.NOT_RUN


def test_thin_structures_get_the_wider_volume_limit():
    p = ph.thin_plates([2.0, 12.0])
    meshes = build_meshes(p.labels, p.table).meshes
    results = {k: check_roundtrip(m.reference, p.labels, m.structure.label) for k, m in meshes.items()}
    assert results["plate_2mm"].thin_or_small and not results["plate_12mm"].thin_or_small
    limit = {
        k: next(g for g in r.gates if g.check == "mesh_volume_change").values["limit_pct"]
        for k, r in results.items()
    }
    assert limit == {"plate_2mm": 5.0, "plate_12mm": 2.0}


def test_limits_are_parameters():
    p = ph.sphere(20)
    m = build_meshes(p.labels, p.table).meshes["sphere"].display
    assert check_roundtrip(m, p.labels, 1).passed
    strict = RoundTripLimits(deviation_p95_voxels=0.1)
    assert _failed(check_roundtrip(m, p.labels, 1, limits=strict)) == {"mesh_deviation_p95"}


def test_missing_label_is_an_error():
    p = ph.sphere(5)
    m = build_meshes(p.labels, p.table).meshes["sphere"].reference
    with pytest.raises(ValueError, match="no voxel"):
        check_roundtrip(m, p.labels, 2)


@all_grids
def test_revoxelising_large_oblique_triangles(grid):
    # A twelve-triangle cube, turned so that no face follows the grid. Truth: its analytic inside.
    turn = ph.rotation_xyz(31, 17, 43)
    box = ph.Box((1.3, -2.1, 0.7), (22.0, 22.0, 22.0), turn)
    unit = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]) * 11.0
    quads = np.array(
        [[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]]
    )
    mesh = TriangleMesh(
        unit @ turn.T + box.centre, np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])
    )
    labels = ph.sphere(20, **grid).labels
    index = np.argwhere(np.ones(labels.shape, bool))
    d = box.signed_distance(labels.index_to_patient(index)).reshape(labels.shape)
    clear = np.abs(d) > 1e-4  # centres on the surface may go either way
    assert np.array_equal(revoxelise(mesh, labels)[clear], (d < 0)[clear])


def _nearest_by_brute_force(points, mesh):
    """Exact point-to-triangle distance over all triangles, written without VTK."""
    best = np.full(len(points), np.inf)
    for a, b, c in mesh.points[mesh.triangles]:
        n = np.cross(b - a, c - a)
        n = n / np.linalg.norm(n)
        height = (points - a) @ n
        foot = points - height[:, None] * n
        inside = np.ones(len(points), bool)
        edge = np.full(len(points), np.inf)
        for s, e in ((a, b), (b, c), (c, a)):
            inside &= np.cross(e - s, foot - s) @ n >= 0
            along = np.clip((points - s) @ (e - s) / ((e - s) @ (e - s)), 0, 1)
            edge = np.minimum(edge, np.linalg.norm(points - s - along[:, None] * (e - s), axis=1))
        best = np.minimum(best, np.where(inside, np.abs(height), edge))
    return best


def test_distance_agrees_with_an_independent_calculation():
    p = ph.sphere(4, spacing=(0.5, 0.5, 2.2), direction=OBLIQUE)
    mesh = build_meshes(p.labels, p.table).meshes["sphere"].display
    points = np.random.default_rng(3).uniform(-8, 8, (500, 3))
    expected = _nearest_by_brute_force(points, mesh)
    assert np.allclose(distance_to_surface(points, mesh), expected, atol=1e-9)


def test_mask_surface_and_sampling_keep_the_area():
    p = ph.cube(10.0, spacing=(1.0, 1.0, 2.0), shape=(16, 16, 11))
    voxels = p.mask("cube").data
    size = np.array([np.ptp(n) + 1 for n in np.nonzero(voxels)]) * p.labels.spacing
    area = 2 * (size[0] * size[1] + size[1] * size[2] + size[0] * size[2])
    surface = mask_surface(p.mask("cube"))
    for side in (0.7, 100.0):  # with and without dividing triangles
        points, weight = surface_samples(surface, side)
        assert weight.sum() == pytest.approx(area)
        assert np.allclose(np.average(points, axis=0, weights=weight), 0, atol=1e-9)


def test_weighted_percentile():
    assert weighted_percentile(np.array([3.0, 1.0, 2.0]), np.array([1.0, 98.0, 1.0]), 95) == 1.0
    assert weighted_percentile(np.arange(100.0), np.ones(100), 95) == 94.0
