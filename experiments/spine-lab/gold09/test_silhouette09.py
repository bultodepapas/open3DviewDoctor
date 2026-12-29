"""Closed synthetic slabs with known projected openings."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
from silhouette09 import compare

Z = [(0, 0, 1)]


def slab(hole=None, bounds=(0, 0, 508, 508), depth=0):
    points, triangles = [], []

    def quad(a, b, c, d):
        triangles.extend(((a, b, c), (a, c, d)))

    for x, y, u, v in [bounds, hole] if hole else [bounds]:
        for z in (depth, depth + 20):
            points.extend([(x, y, z), (u, y, z), (u, v, z), (x, v, z)])
    for i in range(4):
        j = (i + 1) % 4
        quad(i, j, j + 4, i + 4)
        if hole:
            quad(i + 8, i + 12, j + 12, j + 8)
            quad(i, i + 8, j + 8, j)
            quad(i + 4, j + 4, j + 12, i + 12)
    if not hole:
        quad(0, 3, 2, 1)
        quad(4, 5, 6, 7)
    return SimpleNamespace(points=np.array(points), triangles=np.array(triangles))


def test_fill_and_open_in_one_view_only():
    ring, solid = slab((50, 50, 150, 150)), slab()
    result = compare(ring, solid)
    json.dumps(result, allow_nan=False)
    assert result["passed"] is False
    assert result["lost"] == 1 and result["added"] == 0
    assert [v["changed_px"] for v in result["views"]] == [0, 0, 10000]
    reverse = compare(solid, ring)
    assert not reverse["passed"] and reverse["lost"] == 0 and reverse["added"] == 1


def test_overlap_and_replacement_at_equal_counts():
    ring = slab((50, 50, 150, 150))
    shifted = slab((60, 60, 160, 160))
    matched = compare(ring, shifted, Z)
    assert matched["passed"] and matched["views"][0]["matched"] == 1
    assert matched["views"][0]["changed_px"] == 3800
    # Moving the whole mesh must also move the opening within the shared grid.
    shifted.points[:, 0] += 120
    result = compare(ring, shifted, Z)
    assert not result["passed"] and result["lost"] == result["added"] == 1


def test_split_and_merge_match_only_once():
    ring = slab((100, 100, 400, 400))
    bar = slab(bounds=(210, 50, 230, 450), depth=30)
    split = SimpleNamespace(
        points=np.vstack([ring.points, bar.points]),
        triangles=np.vstack([ring.triangles, bar.triangles + len(ring.points)]),
    )
    forward = compare(ring, split, Z)
    back = compare(split, ring, Z)
    assert forward["views"][0]["matched"] == back["views"][0]["matched"] == 1
    assert forward["added"] == back["lost"] == 1
    assert forward["lost"] == back["added"] == 0


def test_nested_opening_must_preserve_at_least_half_in_both_directions():
    ring = slab((50, 50, 150, 150))
    small = slab((60, 60, 64, 64))
    assert not compare(ring, small, Z)["passed"]
    assert not compare(small, ring, Z)["passed"]


def test_unused_vertex_cannot_reduce_resolution():
    solid = slab()
    solid.points = np.vstack([solid.points, [5080, 0, 0]])
    with pytest.raises(ValueError, match="Unused"):
        compare(slab((50, 50, 60, 60)), solid, Z)


def test_size_cutoff_and_subdivision():
    ring = slab((50, 50, 54, 54))
    result = compare(ring, slab(), Z)
    assert result["min_area_px"] == 16 and result["lost"] == 1
    assert compare(slab((50, 50, 53, 55)), slab(), Z)["passed"]
    t = ring.triangles
    centre = np.arange(len(t)) + len(ring.points)
    refined = SimpleNamespace(
        points=np.vstack([ring.points, ring.points[t].mean(axis=1)]),
        triangles=np.vstack([np.column_stack((t[:, i - 1], t[:, i], centre)) for i in range(3)]),
    )
    unchanged = compare(ring, refined, [*Z, (1, 2, -3)], size=256)
    assert unchanged["passed"] and unchanged["min_area_px"] == 4
    assert all(view["changed_px"] == 0 for view in unchanged["views"])


@pytest.mark.parametrize("directions", [[], [(0, 0, 0)], [(0, np.nan, 1)], [(1, 2)]])
def test_invalid_directions_cannot_pass(directions):
    with pytest.raises(ValueError):
        compare(slab(), slab(), directions)
