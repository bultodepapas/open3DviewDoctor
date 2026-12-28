"""Do two surfaces of a model run into each other, or does one lie inside the other?

Two questions, because neither answers for the other. *Crossings* are pairs of triangles that pass
through one another. A surface that lies wholly inside another has none, and is found by asking
which points of one lie inside the other. The deepest such point says how far they overlap.

Triangles that lie in one plane only touch, and so do surfaces that overlap by no more than the
tolerance: two structures that share a border are not two that collide. Where a crossing runs exactly
along the edges of a mesh, as between boxes on one grid, no triangle passes through another and the
count is 0; the depth still tells, so ask ``overlap``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from .distance import signed_distance_to_surface, surface_samples
from .surface import TriangleMesh, mesh_stats

#: What overlaps by less than this only touches, in mm. A choice, well below any voxel.
TOLERANCE_MM = 0.01
#: What rounding can do to a coordinate, in mm.
_ROUNDING = 1e-6
_CHUNK = 500_000


@dataclass(frozen=True)
class Contact:
    crossings: int
    """Pairs of triangles, one of each surface, that pass through one another."""
    crossing_at: np.ndarray
    """(crossings, 3) the middle of each crossing, patient LPS mm."""
    depth_mm: float
    """How far the deepest point of either surface lies inside the other one; 0: none does."""
    deepest_at: tuple[float, float, float] | None
    first_inside_second: int
    """Closed parts of the first surface that lie wholly inside the second one."""
    second_inside_first: int
    gap_mm: float
    """Smallest distance found between the surfaces. 0 where they touch, cross or overlap."""
    nearest_at: tuple[float, float, float]

    @property
    def overlap(self) -> bool:
        return bool(self.crossings or self.depth_mm > 0)


def contact(
    first: TriangleMesh, second: TriangleMesh, tolerance_mm: float = TOLERANCE_MM, max_side: float = 1.0
) -> Contact:
    """Both meshes must be closed, with triangles facing outwards.

    Depth and gap are read at every corner and at places at most ``max_side`` apart on the
    triangles, with the exact distance from there: they can be off by half of ``max_side``.
    """
    for mesh in (first, second):
        facts = mesh_stats(mesh)
        if not facts.watertight or facts.signed_volume_mm3 <= 0:
            raise ValueError("contact is defined between closed surfaces that face outwards")
    ways = [_against(a, b, max_side) for a, b in ((first, second), (second, first))]
    depth, deepest = 0.0, None
    for w in ways:
        most = int(np.argmin(w.signed))
        if -w.signed[most] > max(depth, tolerance_mm):
            depth, deepest = float(-w.signed[most]), tuple(float(x) for x in w.points[most])
    # Two nearly parallel surfaces cross at so small an angle that no triangle reaches far through
    # another. Once a point is known to lie inside, every crossing counts, however shallow.
    limit = _ROUNDING if deepest else tolerance_mm
    at = _crossing_pairs(first, second, [w.near for w in ways], limit)
    inside = [
        _parts_inside(mesh, w, crossed, tolerance_mm)
        for mesh, w, crossed in ((first, ways[0], at.first), (second, ways[1], at.second))
    ]
    gaps = [int(np.argmin(np.abs(w.signed))) for w in ways]
    mm = [abs(float(w.signed[n])) for w, n in zip(ways, gaps, strict=True)]
    best = int(np.argmin(mm))
    return Contact(
        crossings=len(at.first),
        crossing_at=at.places,
        depth_mm=depth,
        deepest_at=deepest,
        first_inside_second=inside[0],
        second_inside_first=inside[1],
        gap_mm=0.0 if len(at.first) or depth > 0 else mm[best],
        nearest_at=tuple(float(x) for x in ways[best].points[gaps[best]]),
    )


def self_crossings(mesh: TriangleMesh, tolerance_mm: float = TOLERANCE_MM) -> np.ndarray:
    """(n, 2) pairs of triangles of one surface that pass through one another, or that are folded
    flat onto each other along the edge they share.

    Triangles that share a corner are looked at like all others: two of them always meet in that
    corner, and they cross when they meet in more than it.
    """
    t = mesh.triangles
    corners = mesh.points[t]
    a, b = _candidates(corners, corners)
    once = a < b
    a, b = a[once], b[once]
    hit = np.zeros(len(a), dtype=bool)
    for some in _chunks(len(a)):
        i, j = a[some], b[some]
        shared = (t[i][:, :, None] == t[j][:, None, :]).any(2).sum(1)
        crossed, _ = _cross(corners[i], corners[j], tolerance_mm)
        # Two triangles with a common edge can only fold; three common corners are one sheet twice.
        hit[some] = np.where(shared == 2, False, crossed) | (shared == 3)
        edge = np.flatnonzero(shared == 2)
        hit[some.start + edge] = _folded(mesh.points, t[i[edge]], t[j[edge]], tolerance_mm)
    return np.column_stack([a[hit], b[hit]])


@dataclass(frozen=True)
class _Way:
    """One surface seen from the other."""

    points: np.ndarray
    signed: np.ndarray
    """Distance to the other surface, negative inside it. The mesh's own points come first. A point
    outside the other's box that cannot be the nearest one has a lower limit instead."""
    near: np.ndarray
    """Triangles that can reach the other surface."""


def _against(source: TriangleMesh, other: TriangleMesh, max_side: float) -> _Way:
    points, _ = surface_samples(source, max_side)
    # No spot of a triangle is farther from any corner of it than its longest side. So the nearest
    # corner of the other surface limits the distance to it from above and from below, and far
    # points, which take the longest, need not be measured.
    to_corner = cKDTree(other.points[np.unique(other.triangles)]).query(points, workers=-1)[0]
    signed = to_corner - _sides(other).max()
    low, high = other.points.min(axis=0), other.points.max(axis=0)
    exact = (signed <= to_corner.min()) | np.all((points >= low) & (points <= high), axis=1)
    signed[exact] = signed_distance_to_surface(points[exact], other)
    side = _sides(source)
    near = np.abs(signed[source.triangles]).max(axis=1) <= side
    return _Way(points, signed, np.flatnonzero(near))


def _sides(mesh: TriangleMesh) -> np.ndarray:
    """The longest side of every triangle."""
    corners = mesh.points[mesh.triangles]
    return np.linalg.norm(corners - np.roll(corners, -1, axis=1), axis=2).max(axis=1)


def _parts_inside(mesh: TriangleMesh, way: _Way, crossed: np.ndarray, tolerance: float) -> int:
    """How many closed parts of ``mesh`` have no crossing and lie inside the other surface."""
    t = mesh.triangles
    n = len(mesh.points)
    rows, cols = t.ravel(), np.roll(t, -1, axis=1).ravel()
    _, part = connected_components(coo_matrix((np.ones(len(rows), np.int8), (rows, cols)), shape=(n, n)), directed=False)
    held = 0
    used = np.zeros(n, dtype=bool)
    used[rows] = True
    signed = way.signed[:n]
    for p in np.unique(part[t[:, 0]]):
        own = used & (part == p)
        deep = signed[own]
        held += bool(deep.max() <= tolerance and deep.min() < -tolerance and not (part[t[crossed, 0]] == p).any())
    return held


@dataclass(frozen=True)
class _Pairs:
    first: np.ndarray
    second: np.ndarray
    places: np.ndarray


def _crossing_pairs(first: TriangleMesh, second: TriangleMesh, near: list[np.ndarray], tolerance: float) -> _Pairs:
    one, two = (m.points[m.triangles[n]] for m, n in zip((first, second), near, strict=True))
    a, b = _candidates(one, two)
    hits, places = [], []
    for some in _chunks(len(a)):
        crossed, middle = _cross(one[a[some]], two[b[some]], tolerance)
        hits.append(some.start + np.flatnonzero(crossed))
        places.append(middle[crossed])
    hit = np.concatenate(hits) if hits else np.zeros(0, dtype=np.int64)
    where = np.concatenate(places) if places else np.zeros((0, 3))
    return _Pairs(near[0][a[hit]], near[1][b[hit]], where)


def _chunks(n: int) -> list[slice]:
    return [slice(k, min(k + _CHUNK, n)) for k in range(0, n, _CHUNK)]


def _candidates(one: np.ndarray, two: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Pairs of triangles (n, 3, 3) whose boxes meet.

    The second set is grouped by size, so that one large triangle does not make every small one
    look near.
    """
    if not len(one) or not len(two):
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    low, high = (one.min(1), two.min(1)), (one.max(1), two.max(1))
    centre = tuple((lo + hi) / 2 for lo, hi in zip(low, high, strict=True))
    reach = tuple(np.linalg.norm(hi - lo, axis=1) / 2 for lo, hi in zip(low, high, strict=True))
    size = np.ceil(np.log2(np.maximum(reach[1], 1e-9))).astype(int)
    first, other = [], []
    for s in np.unique(size):
        group = np.flatnonzero(size == s)
        found = cKDTree(centre[1][group]).query_ball_point(
            centre[0], reach[0] + reach[1][group].max(), workers=-1, return_sorted=False
        )
        count = np.fromiter(map(len, found), np.int64, len(found))
        if not count.any():
            continue
        a = np.repeat(np.arange(len(one)), count)
        b = group[np.concatenate([np.asarray(x, dtype=np.int64) for x in found if x])]
        meet = np.all((low[0][a] <= high[1][b]) & (low[1][b] <= high[0][a]), axis=1)
        first.append(a[meet])
        other.append(b[meet])
    if not first:
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    return np.concatenate(first), np.concatenate(other)


def _normals(x: np.ndarray) -> np.ndarray:
    n = np.cross(x[:, 1] - x[:, 0], x[:, 2] - x[:, 0])
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)


def _cross(one: np.ndarray, two: np.ndarray, tolerance: float) -> tuple[np.ndarray, np.ndarray]:
    """Per pair: do the triangles pass through one another along more than ``tolerance``; and the
    middle of the piece they share.

    Each must have corners on both sides of the other's plane, farther than the tolerance. Then
    both planes meet in a line, each triangle covers a stretch of it, and the stretches overlap.
    """
    n1, n2 = _normals(one), _normals(two)
    d1 = np.einsum("pcx,px->pc", one - two[:, :1], n2)
    d2 = np.einsum("pcx,px->pc", two - one[:, :1], n1)
    hit = (d1.min(1) < -tolerance) & (d1.max(1) > tolerance)
    hit &= (d2.min(1) < -tolerance) & (d2.max(1) > tolerance)
    middle = np.zeros((len(one), 3))
    k = np.flatnonzero(hit)
    if len(k):
        along = np.cross(n1[k], n2[k])
        along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-30)
        start = one[k, 0]
        lo1, hi1, p1 = _stretch(one[k], d1[k], along, start)
        lo2, hi2, _ = _stretch(two[k], d2[k], along, start)
        lo, hi = np.maximum(lo1, lo2), np.minimum(hi1, hi2)
        hit[k] = hi - lo > tolerance
        middle[k] = p1 + ((lo + hi) / 2 - np.einsum("px,px->p", p1 - start, along))[:, None] * along
    return hit, middle


def _stretch(x: np.ndarray, d: np.ndarray, along: np.ndarray, start: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Where a triangle meets a plane that it straddles (``d``: its corners' distances): the two
    ends, as lengths along the line, and one point on it."""
    low, high = np.full(len(x), np.inf), np.full(len(x), -np.inf)
    spot = np.zeros((len(x), 3))
    for a, b in ((0, 1), (1, 2), (2, 0)):
        da, db = d[:, a], d[:, b]
        cut = (da * db <= 0) & (da != db)
        w = np.where(cut, da / np.where(cut, da - db, 1.0), 0.0)
        p = x[:, a] + w[:, None] * (x[:, b] - x[:, a])
        s = np.einsum("px,px->p", p - start, along)
        low = np.where(cut, np.minimum(low, s), low)
        high = np.where(cut, np.maximum(high, s), high)
        spot[cut] = p[cut]
    return low, high, spot


def _folded(points: np.ndarray, one: np.ndarray, two: np.ndarray, tolerance: float) -> np.ndarray:
    """Per pair with a common edge: does the second lie flat on the first, on the same side?"""
    if not len(one):
        return np.zeros(0, dtype=bool)
    rows = np.arange(len(one))
    alone1 = (one[:, :, None] != two[:, None, :]).all(2).argmax(1)
    alone2 = (two[:, :, None] != one[:, None, :]).all(2).argmax(1)
    a, b = points[one[rows, (alone1 + 1) % 3]], points[one[rows, (alone1 + 2) % 3]]
    p, q = points[one[rows, alone1]], points[two[rows, alone2]]
    edge = (b - a) / np.maximum(np.linalg.norm(b - a, axis=1, keepdims=True), 1e-30)

    def out(x: np.ndarray) -> np.ndarray:
        return x - a - np.einsum("px,px->p", x - a, edge)[:, None] * edge

    u, v = out(p), out(q)
    normal = _normals(np.stack([a, b, p], axis=1))
    flat = np.abs(np.einsum("px,px->p", q - a, normal)) <= tolerance
    return flat & (np.einsum("px,px->p", u, v) > tolerance**2)
