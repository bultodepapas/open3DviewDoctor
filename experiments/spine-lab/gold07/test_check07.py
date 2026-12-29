"""Synthetic closed surfaces and invalid mesh edits."""

import json

import numpy as np
import pytest
from check07 import check_edit, check_preserved_edit

from trasluz.mesh import TriangleMesh, mesh_stats
from trasluz.mesh.manifold import split_to_manifold

P = np.vstack([np.zeros(3), np.eye(3)])
T = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
BASE = TriangleMesh(P, T)
MASK = np.array([True, False, False, False])


def moved(delta):
    p = P.copy()
    p[0] += delta
    return TriangleMesh(p, T)


def test_local_motion_inclusive_bound_and_no_op():
    trial = moved([-0.25, 0, 0])
    summary = check_edit(BASE, trial, MASK, 0.25)
    assert json.loads(json.dumps(summary, allow_nan=False)) == {
        "changed_vertices": 1,
        "permitted_vertices": 1,
        "max_movement_mm": 0.25,
        "bound_mm": 0.25,
    }
    assert check_edit(BASE, BASE, np.zeros_like(MASK), 0)["changed_vertices"] == 0


def test_strict_scope_and_indexing():
    for trial in (
        moved([-0.2, -0.2, 0]),
        TriangleMesh(P + 1e-200, T),
        TriangleMesh(P, T[::-1]),
        TriangleMesh(np.vstack([P, [2, 2, 2]]), T),
    ):
        with pytest.raises(ValueError):
            check_edit(BASE, trial, MASK, 0.25)


def test_invalid_controls():
    for mask in (MASK.astype(int), MASK[:, None], MASK[:3], MASK.tolist()):
        with pytest.raises(ValueError):
            check_edit(BASE, BASE, mask, 0)
    for bound in (-1, np.nan, np.inf, True, None, 10**500):
        with pytest.raises(ValueError):
            check_edit(BASE, BASE, MASK, bound)


def test_revalidate_mutable_arrays_at_both_endpoints():
    bad = moved([0, 0, 0])
    bad.points[0, 0] = np.nan
    for invalid in (bad, moved([0.5, 0.5, 0]), moved([2, 2, 2]), moved([0.5, 0.5, -1e-14])):
        for a, b in ((BASE, invalid), (invalid, BASE)):
            with pytest.raises(ValueError):
                check_edit(a, b, MASK, 5)


def test_numeric_overflow_and_stale_indices_fail_closed():
    mesh = TriangleMesh(P * 1e300, T.copy())
    with pytest.raises(ValueError, match="Numeric range"):
        check_edit(mesh, mesh, MASK, 0)
    mesh.triangles[0, 0] = -1
    with pytest.raises(ValueError, match="does not exist"):
        check_edit(mesh, mesh, MASK, 0)


def test_open_miswound_reversed_and_disconnected_parents():
    for invalid in (
        TriangleMesh(P, T[:-1]),
        TriangleMesh(P, np.vstack([T[0, ::-1], T[1:]])),
        TriangleMesh(P, T[:, ::-1]),
        TriangleMesh(np.vstack([P, P + 3]), np.vstack([T, T + 4])),
        TriangleMesh(np.vstack([P, [2, 2, 2]]), T),
    ):
        with pytest.raises(ValueError):
            check_edit(invalid, invalid, np.ones(len(invalid.points), bool), 0)


def test_two_outward_shells_sharing_one_vertex_are_pinched():
    other = np.array([0, 4, 5, 6])[T[:, ::-1]]
    mesh = TriangleMesh(np.vstack([P, -P[1:]]), np.vstack([T, other]))
    assert mesh_stats(mesh).watertight and mesh_stats(mesh).signed_volume_mm3 > 0
    with pytest.raises(ValueError, match="Pinched"):
        check_edit(mesh, mesh, np.ones(7, bool), 0)


def test_self_crossing_with_no_reversed_faces_at_either_endpoint():
    # Push one apex of a concave octahedron through an opposite triangle.
    points = [[1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0], [0.4, 0.2, -0.2], [0, 0, -1]]
    top = [[i, (i + 1) % 4, 4] for i in range(4)]
    bottom = [[b, a, 5] for a, b, _ in top]
    a = TriangleMesh(points, top + bottom)
    points[4][2] = -0.6
    b = TriangleMesh(points, top + bottom)
    assert np.all((a.area_vectors() * b.area_vectors()).sum(1) > 0)
    for original, trial in ((a, b), (b, a)):
        with pytest.raises(ValueError, match="Self-crossing"):
            check_edit(original, trial, np.arange(6) == 4, 1)


def test_flipped_faces_even_when_both_surfaces_are_valid():
    rotated = TriangleMesh(P * [-1, -1, 1], T)
    with pytest.raises(ValueError, match="Flipped"):
        check_edit(BASE, rotated, ~MASK, 2)


def test_manifold_split_locks_both_copies_and_incident_triangles():
    # Two shells at a corner and a third isolated shell.
    points = np.vstack([P, -P[1:], P + 4])
    faces = np.vstack([T, np.array([0, 4, 5, 6])[T[:, ::-1]], T + 7])
    pinched = TriangleMesh(points, faces)
    with pytest.raises(ValueError, match="Pinched"):
        check_preserved_edit(pinched, pinched, np.zeros(11, bool), 0)
    triangles, source = split_to_manifold(faces, np.repeat(np.arange(3), 4), len(points))
    mesh = TriangleMesh(points[source].mean(axis=1), triangles)
    allowed = (mesh.points > 3).all(axis=1)
    trial = TriangleMesh(mesh.points + allowed[:, None] * [0.125, 0, 0], triangles)
    result = check_preserved_edit(mesh, trial, allowed, 0.125)
    assert result["shells"] == 3 and result["edited_shells"] == 1
    assert result["locked_coincident_vertices"] == 2
    assert result["preserved_fine_pairs"] == 0
    json.dumps(result, allow_nan=False)
    for i in np.flatnonzero(~allowed):
        changed = mesh.points.copy()
        changed[i, 0] += 0.01
        with pytest.raises(ValueError, match="Coincident"):
            check_preserved_edit(mesh, TriangleMesh(changed, triangles), np.ones(12, bool), 1)


def three_shells(offset, shift=0):
    points = np.vstack([P, -P + offset, P + 4 + shift])
    return TriangleMesh(points, np.vstack([T, 4 + T[:, ::-1], 8 + T]))


def test_fine_only_crossings_survive_only_on_unchanged_faces():
    parent = three_shells(0.002)
    result = check_preserved_edit(parent, three_shells(0.002, 0.1), np.arange(12) >= 8, 1)
    assert result["preserved_fine_pairs"] == 6
    # Reject new crossings, removing existing ones, and shifting existing pairs.
    separated = three_shells(-0.002)
    for a, b in ((separated, parent), (parent, separated), (parent, three_shells(0.003))):
        with pytest.raises(ValueError, match="fine tolerance"):
            check_preserved_edit(a, b, np.ones(12, bool), 1)
    with pytest.raises(ValueError, match="Coincident"):
        check_preserved_edit(separated, three_shells(0), np.ones(12, bool), 1)
    blocked = three_shells(0.2)
    with pytest.raises(ValueError, match="Self-crossing"):
        check_preserved_edit(blocked, blocked, np.zeros(12, bool), 0)


def test_unchanged_cavity_is_frozen_and_edited_shell_must_face_outward():
    p = np.vstack([5 * P, P + 0.5])
    t = np.vstack([T, T[:, ::-1] + 4])
    mesh = TriangleMesh(p, t)
    outer = np.arange(8) < 4
    trial = TriangleMesh(p + outer[:, None] * [0.125, 0, 0], t)
    assert check_preserved_edit(mesh, trial, outer, 0.125)["edited_shells"] == 1
    cavity = TriangleMesh(p + (~outer)[:, None] * [0.125, 0, 0], t)
    assert mesh_stats(cavity).signed_volume_mm3 > 0
    with pytest.raises(ValueError, match="outward"):
        check_preserved_edit(mesh, cavity, ~outer, 0.125)
