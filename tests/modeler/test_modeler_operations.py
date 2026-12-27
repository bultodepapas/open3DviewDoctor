"""The shapes the workshop makes, against shapes that are known."""

from __future__ import annotations

import numpy as np
import pytest
from modeler import meshes, operations

from trasluz.mesh import TriangleMesh, mesh_stats


def closed(points, triangles):
    s = mesh_stats(TriangleMesh(points, triangles))
    return s.watertight and s.signed_volume_mm3 > 0


def piece_of(inside, shape=(60, 60, 20), spacing=(1.0, 1.0, 4.0)):
    """A Piece from a function of positions in mm, centred on the grid."""
    from trasluz.modeler.evidence import signed_outline

    affine = np.diag([*spacing, 1.0])
    affine[:3, 3] = -(np.array(shape) - 1) / 2 * spacing
    index = np.stack(np.meshgrid(*map(np.arange, shape), indexing="ij"), axis=-1)
    mask = inside(index @ affine[:3, :3].T + affine[:3, 3])
    outline = signed_outline(mask, spacing[:2]).astype(float)
    none = np.zeros((0, 3))
    return operations.Piece(
        none, none.astype(int), none, none.astype(int), mask, outline, affine, 1.0, (0, shape[2] - 1)
    )


@pytest.mark.parametrize("seed", range(6))
def test_a_surface_from_any_field_is_closed(seed):
    field = operations.blur(np.random.default_rng(seed).normal(size=(12, 13, 14)), 1.0, (0, 1, 2))
    field[[0, -1]] = field[:, [0, -1]] = field[:, :, [0, -1]] = -1
    points, triangles = meshes.surface_of(field)
    assert mesh_stats(TriangleMesh(points, triangles)).watertight


def test_a_tube_follows_a_known_rod():
    way = np.array([0.0, 0.5, 1.0]) / np.linalg.norm([0, 0.5, 1])

    def rod(p):
        along = p @ way
        return (np.linalg.norm(p - along[..., None] * way, axis=-1) <= 5) & (np.abs(along) <= 30)

    piece = piece_of(rod)
    points, triangles = operations.tube(piece, smooth=5, sides=24)
    assert closed(points, triangles)
    along = points @ way
    middle = np.abs(along) < 20
    radius = np.linalg.norm(points - along[:, None] * way, axis=1)[middle]
    assert radius.mean() == pytest.approx(5, abs=0.3) and np.abs(radius - 5).max() < 1.0
    assert along.max() == pytest.approx(30, abs=2.5) and along.min() == pytest.approx(-30, abs=2.5)


def all_pairs(a, b):
    d = np.linalg.norm(a[:, None] - b[None], axis=2)
    i, j = np.unravel_index(d.argmin(), d.shape)
    return float(d[i, j]), int(i), int(j)


@pytest.mark.parametrize("seed", range(4))
def test_the_closest_voxels_are_those_of_a_search_over_all_pairs(seed, monkeypatch):
    rng = np.random.default_rng(seed)
    a, b = rng.normal(size=(400, 3)) * 20, rng.normal(size=(300, 3)) * 20 + [90, 0, 0]
    found = operations._closest(a, b)
    assert found[1:] == all_pairs(a, b)[1:] and found[0] == pytest.approx(all_pairs(a, b)[0])


def test_the_rim_of_a_box_is_its_outer_layer():
    box = np.argwhere(np.ones((6, 7, 8), dtype=bool)) + 3
    inner = ((box > 3) & (box < [8, 9, 10])).all(axis=1)
    assert np.array_equal(operations._rim(box), np.flatnonzero(~inner))


def test_two_large_pieces_are_joined_with_little_memory():
    """All pairs of two bones at once took more memory than a step may have."""
    import tracemalloc

    def two(p):
        return (np.abs(p[..., :2]).max(axis=-1) <= 24) & (np.abs(np.abs(p[..., 2]) - 21) <= 17)

    piece = piece_of(two)
    sizes = [len(v) for v in operations._pieces(piece.mask)]
    assert len(sizes) == 2 and 24 * sizes[0] * sizes[1] > 6e9  # what all pairs would take
    tracemalloc.start()
    points, triangles = operations.bridge(piece, **operations.check_parameters("bridge", {}))
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert closed(points, triangles) and peak < 1e9


def test_no_point_moves_further_than_an_operation_promises():
    piece = piece_of(lambda p: np.linalg.norm(p, axis=-1) <= 14)
    piece.points, piece.triangles = operations.rebuild(piece, **operations.check_parameters("rebuild", {}))
    assert closed(piece.points, piece.triangles)

    def furthest(name, **given):
        points, _ = operations.NUMPY_OPERATIONS[name](piece, **operations.check_parameters(name, given))
        return np.linalg.norm(points - piece.points, axis=1)

    assert furthest("smooth", limit_px=0.3, steps=60).max() <= 0.3 + 1e-9
    assert furthest("restore_volume", limit_px=0.2).max() <= 0.2 + 1e-9
    moved = furthest("fair", at_slice_px=0.1, between=0.1, steps=60)
    share = operations._between(piece, piece.points)  # 0 on a slice, 1 halfway between two
    assert share.min() < 0.25 and (moved <= (1 - share) * 0.1 + share * 0.4 + 1e-9).all()


def test_rebuilding_keeps_the_outline_on_the_slices():
    piece = piece_of(lambda p: np.linalg.norm(p / [1, 1.5, 2], axis=-1) <= 12)
    for given in ({}, {"reach": 2.0}, {"curve": 0.0}, {"follow": 1.0}):
        points, triangles = operations.rebuild(piece, **operations.check_parameters("rebuild", given))
        assert closed(points, triangles)
        index = piece.to_index(points)
        near = np.abs(index[:, 2] - np.rint(index[:, 2])) <= 0.11  # the points nearest to a slice
        at = np.rint(index[near]).astype(int)
        assert near.any() and np.abs(piece.outline[tuple(at.T)]).max() <= 2.0


def test_volume_is_put_back():
    piece = piece_of(lambda p: np.linalg.norm(p, axis=-1) <= 14)
    piece.points, piece.triangles = operations.rebuild(piece, **operations.check_parameters("rebuild", {}))
    points, triangles = operations.restore_volume(piece, limit_px=0.5)
    wanted = piece.mask.sum() * 4.0
    assert meshes.signed_volume(points, triangles) == pytest.approx(wanted, rel=1e-3)
