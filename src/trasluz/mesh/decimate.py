"""Fewer triangles for a whole label map at once, within a stated tolerance.

The input is one surface complex: every triangle lies between two labels, and
neighbouring structures use the same triangles on their common boundary. It is
simplified as one object, so both neighbours receive the same simplified
boundary and no gap can open between them, at any level.

Method: half-edge collapses ranked by the quadric error of Garland and Heckbert.
A collapse moves a point onto a neighbouring point, so every remaining point is
an unmoved point of the input. Collapses are done in passes over sets that do not
touch each other; the result does not depend on the number of threads.

What is never done:

- a point where a structure touches itself, or where four or more sheets meet, is
  never removed, and a point on a line where three or more sheets meet only moves
  along that line, so the kinds of contact between structures stay as they are;
- a collapse that would join two sheets, close a tunnel or turn a triangle over
  is refused.

``tolerance_mm`` limits the root mean square distance to the planes of the
triangles a point stands for. That is an estimate, not a bound on the largest
distance. ``levels.py`` measures the largest distance afterwards and enforces it.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from .threads import in_threads

#: Smallest allowed cosine between a triangle's direction before and after a collapse.
_MIN_COSINE = 0.3
#: Smallest allowed shape quality after a collapse (1 equilateral, 0 degenerate).
_MIN_QUALITY = 0.02
#: How many refused moves are remembered per point, until something near it changes.
_MEMORY = 6
#: Prefers short collapses where the surface is flat and every choice costs nothing.
_LENGTH_WEIGHT = 1e-4


@dataclass(frozen=True)
class SurfaceComplex:
    """All boundaries of a label map as triangles that share corners.

    ``sides`` (m, 2): number of the structure on the inside and on the outside of
    each triangle, 0 for none; the triangle's normal points from the first to the
    second. ``voxels`` (m, 2): the voxel behind each side in the input grid, which
    tells apart the sheets of a structure that touches itself along an edge.
    """

    points: np.ndarray
    triangles: np.ndarray
    sides: np.ndarray
    voxels: np.ndarray


def _edges(triangles: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Sorted keys (low * n + high) of all distinct edges, and triangles per edge."""
    a, b = triangles.ravel(), np.roll(triangles, -1, axis=1).ravel()
    key = np.minimum(a, b) * n + np.maximum(a, b)
    key.sort()
    first = np.flatnonzero(np.concatenate([[True], key[1:] != key[:-1]]))
    return key[first], np.diff(np.append(first, len(key)))


def fixed_points(surface: SurfaceComplex) -> np.ndarray:
    """Points that must stay: see the module text. Boolean, one per point."""
    n = len(surface.points)
    t = surface.triangles
    key, count = _edges(t, n)
    low, high = key // n, key % n
    seam = count != 2
    on_seam = np.bincount(low[seam], minlength=n) + np.bincount(high[seam], minlength=n)
    fixed = (on_seam != 0) & (on_seam != 2)
    crowded = count > 3
    fixed[low[crowded]] = fixed[high[crowded]] = True
    # A line whose neighbours change along the way ends there.
    fixed |= _seam_changes(surface, key, count, on_seam)
    # Sheets that meet at a point only: the triangles around it form several fans.
    corner = np.arange(3 * len(t)).reshape(-1, 3)
    side_key = np.minimum(t, np.roll(t, -1, 1)) * n + np.maximum(t, np.roll(t, -1, 1))
    order = np.argsort(side_key.ravel(), kind="stable")
    ordered = side_key.ravel()[order]
    pair = np.flatnonzero(ordered[1:] == ordered[:-1])
    here, there = order[pair], order[pair + 1]
    after = np.roll(corner, -1, 1).ravel()
    flat = t.ravel()
    same = flat[here] == flat[there]
    rows = np.concatenate([here, after[here]])
    cols = np.concatenate(
        [np.where(same, there, after[there]), np.where(same, after[there], there)]
    )
    size = 3 * len(t)
    graph = coo_matrix((np.ones(len(rows), np.int8), (rows, cols)), shape=(size, size))
    _, fan = connected_components(graph, directed=False)
    of_fan = np.zeros(fan.max() + 1, dtype=np.int64)
    of_fan[fan] = flat
    fixed |= np.bincount(of_fan, minlength=n) > 1
    return fixed


def _seam_changes(surface, key, count, on_seam) -> np.ndarray:
    """Points on a seam whose two seam edges do not touch the same structures."""
    n = len(surface.points)
    t = surface.triangles
    a, b = t.ravel(), np.roll(t, -1, axis=1).ravel()
    at = np.searchsorted(key, np.minimum(a, b) * n + np.maximum(a, b))
    seam_side = count[at] != 2
    at, sides = at[seam_side], np.repeat(surface.sides, 3, axis=0)[seam_side]
    # An order-free signature of the labels around an edge.
    mix = _hash(sides[:, 0]) + _hash(sides[:, 1])
    signature = np.zeros(len(key), dtype=np.uint64)
    np.add.at(signature, at, mix)
    seam = np.flatnonzero(count != 2)
    ends = np.concatenate([key[seam] // n, key[seam] % n])
    value = np.concatenate([signature[seam], signature[seam]])
    low = np.full(n, np.iinfo(np.uint64).max, dtype=np.uint64)
    high = np.zeros(n, dtype=np.uint64)
    np.minimum.at(low, ends, value)
    np.maximum.at(high, ends, value)
    return (on_seam > 0) & (low != high)


def _hash(values: np.ndarray) -> np.ndarray:
    """Mixes integers (splitmix64). Used for ties and signatures, always the same."""
    x = values.astype(np.uint64) + np.uint64(0x9E3779B97F4A7C15)
    x = (x ^ (x >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
    x = (x ^ (x >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
    return x ^ (x >> np.uint64(31))


class _Quadrics:
    """Per point: the area-weighted sum of squared distances to its triangles' planes."""

    def __init__(self, points: np.ndarray, triangles: np.ndarray) -> None:
        a, b, c = (points[triangles[:, k]] for k in range(3))
        vector = np.cross(b - a, c - a)
        length = np.sqrt(np.einsum("ij,ij->i", vector, vector))
        unit = vector / np.maximum(length, 1e-300)[:, None]
        offset = -np.einsum("ij,ij->i", unit, a)
        plane = np.concatenate([unit, offset[:, None]], axis=1)
        area = length / 2
        corners, n = triangles.ravel(), len(points)
        self.terms = np.empty((n, 10))
        pairs = [(0, 0), (0, 1), (0, 2), (0, 3), (1, 1), (1, 2), (1, 3), (2, 2), (2, 3), (3, 3)]
        for k, (i, j) in enumerate(pairs):
            value = plane[:, i] * plane[:, j] * area * (1 if i == j else 2)
            self.terms[:, k] = np.bincount(corners, np.repeat(value, 3), n)
        self.weight = np.bincount(corners, np.repeat(area, 3), n)

    def mean_square(self, removed: np.ndarray, target: np.ndarray, points: np.ndarray):
        """Mean squared distance if ``removed`` moves onto ``target``."""
        x, y, z = points[target].T
        q = (self.terms[removed] + self.terms[target]).T
        value = (
            x * (q[0] * x + q[1] * y + q[2] * z + q[3])
            + y * (q[4] * y + q[5] * z + q[6])
            + z * (q[7] * z + q[8])
            + q[9]
        )
        return np.maximum(value, 0) / np.maximum(
            self.weight[removed] + self.weight[target], 1e-300
        )

    def keep(self, used: np.ndarray) -> None:
        self.terms, self.weight = self.terms[used], self.weight[used]

    def merge(self, removed: np.ndarray, target: np.ndarray) -> None:
        np.add.at(self.terms, target, self.terms[removed])
        np.add.at(self.weight, target, self.weight[removed])


class Decimator:
    """Keeps its state between calls, so that a coarser level continues from a finer one."""

    def __init__(self, surface: SurfaceComplex) -> None:
        self._original = surface.points
        self._ids = np.arange(len(surface.points))  # number of each kept point in the input
        self._points = surface.points - surface.points.mean(axis=0)
        self.triangles = surface.triangles.astype(np.int64)
        self.sides, self.voxels = surface.sides, surface.voxels
        self._fixed = fixed_points(surface)
        self._quadrics = _Quadrics(self._points, self.triangles)
        self._tie = _hash(np.arange(len(surface.points)))
        self._refused = np.full((_MEMORY, len(surface.points)), -1, dtype=np.int32)
        self._slot = np.zeros(len(surface.points), dtype=np.int8)

    def surface(self) -> SurfaceComplex:
        """The current surface, with the point numbers of the input."""
        return SurfaceComplex(
            self._original, self._ids[self.triangles], self.sides, self.voxels
        )

    def _drop_unused_points(self) -> None:
        used = np.zeros(len(self._points), dtype=bool)
        used[self.triangles.ravel()] = True
        number = np.cumsum(used) - 1
        self.triangles = number[self.triangles]
        for name in ("_ids", "_points", "_fixed", "_tie", "_slot"):
            setattr(self, name, getattr(self, name)[used])
        old = self._refused[:, used]
        self._refused = np.where((old >= 0) & used[old], number[old], -1).astype(np.int32)
        self._quadrics.keep(used)

    def run(self, tolerance_mm: np.ndarray | float, max_passes: int = 300) -> None:
        """Collapse until nothing more fits ``tolerance_mm`` (one value, or one per input point)."""
        wanted = np.asarray(tolerance_mm, float) ** 2
        everywhere = np.broadcast_to(wanted, len(self._original))
        self._refused[:] = -1
        slow = 0
        for n in range(max_passes):
            if n % 5 == 0:
                self._drop_unused_points()
                tolerance = everywhere[self._ids]
            before = len(self.triangles)
            tried = self._one_pass(tolerance)
            slow = slow + 1 if before - len(self.triangles) < 0.001 * before else 0
            if not tried or slow == 6:
                return

    def _one_pass(self, tolerance: np.ndarray) -> bool:
        n = len(self._points)
        key, count = _edges(self.triangles, n)
        low, high = key // n, key % n
        seam_edge = count != 2
        on_seam = np.zeros(n, dtype=bool)
        on_seam[low[seam_edge]] = on_seam[high[seam_edge]] = True

        target, cost = self._choose(low, high, seam_edge, on_seam, tolerance)
        beaten = np.zeros(n, dtype=bool)
        a, b = cost[low], cost[high]
        first_wins = (a < b) | ((a == b) & (self._tie[low] < self._tie[high]))
        beaten[high[first_wins]] = True
        beaten[low[~first_wins]] = True
        selected = (target >= 0) & ~beaten
        if not selected.any():
            return False
        bad = self._breaks_topology(key, low, high, count, seam_edge, on_seam, selected, target, cost)
        bad |= self._turns_over(selected & ~bad, target)
        bad &= selected
        again = np.flatnonzero(bad)
        self._refused[self._slot[again], again] = target[again]
        self._slot[again] = (self._slot[again] + 1) % _MEMORY
        selected &= ~bad

        removed = np.flatnonzero(selected)
        self._quadrics.merge(removed, target[removed])
        move = np.arange(n)
        move[removed] = target[removed]
        t = move[self.triangles]
        near = np.unique(t[np.any(t != self.triangles, axis=1)])
        self._refused[:, near] = -1  # their surroundings changed: worth trying again
        keep = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 2] != t[:, 0])
        self.triangles = t[keep]
        self.sides, self.voxels = self.sides[keep], self.voxels[keep]
        return True

    def _choose(self, low, high, seam_edge, on_seam, tolerance):
        """Per point: the cheapest allowed neighbour to move onto (-1 for none), and its cost."""

        def rate(job):
            """Allowed moves in one part of the edges, in one direction."""
            rows, forward = job
            v, u = (low[rows], high[rows]) if forward else (high[rows], low[rows])
            ok = ~self._fixed[v] & (~on_seam[v] | seam_edge[rows])
            ok &= ~np.any(self._refused[:, v] == u, axis=0)
            v, u = v[ok], u[ok]
            error = self._quadrics.mean_square(v, u, self._points)
            ok = error <= np.minimum(tolerance[v], tolerance[u])
            v, u, error = v[ok], u[ok], error[ok]
            step = self._points[v] - self._points[u]
            return v, u, error + _LENGTH_WEIGHT * np.einsum("ij,ij->i", step, step)

        cut = np.linspace(0, len(low), len(low) // 200_000 + 2).astype(int)
        jobs = [(slice(int(a), int(b)), way) for way in (True, False) for a, b in pairwise(cut)]
        parts = in_threads(rate, jobs)
        v, u, cost = (np.concatenate([p[k] for p in parts]) for k in range(3))
        n = len(self._points)
        best, target = np.full(n, np.inf), np.full(n, -1, dtype=np.int64)
        np.minimum.at(best, v, cost)
        cheapest = cost == best[v]
        target[v[cheapest]] = -1
        np.maximum.at(target, v[cheapest], u[cheapest])  # equal costs: the higher number
        return target, best

    def _breaks_topology(
        self, key, low, high, count, seam_edge, on_seam, selected, target, cost
    ) -> np.ndarray:
        n = len(self._points)
        a, b = selected[low], selected[high]  # never both: neighbours are not selected together
        v = np.concatenate([low[a], high[b]])
        w = np.concatenate([high[a], low[b]])
        edge_count = np.concatenate([count[a], count[b]])
        edge_seam = np.concatenate([seam_edge[a], seam_edge[b]])
        u = target[v]
        own = w == u
        on_edge = np.zeros(n, dtype=np.int64)
        on_edge[v[own]] = edge_count[own]
        valence = np.bincount(v, minlength=n)
        bad = (valence <= 3) & ~on_seam
        v, w, u, edge_seam = v[~own], w[~own], u[~own], edge_seam[~own]
        new_key = np.minimum(u, w) * n + np.maximum(u, w)
        at = np.minimum(np.searchsorted(key, new_key), len(key) - 1)
        exists = key[at] == new_key
        # The two points may share only the neighbours opposite their common edge.
        bad |= np.bincount(v[exists], minlength=n) != on_edge
        # A triangle on an edge with four or more sheets must stay: its voxel says which
        # of them belong together, and a triangle that took its place would not know.
        bad[v[exists & (count[at] > 3)]] = True
        # A seam loop of three edges would fold onto one edge.
        bad[v[exists & edge_seam]] = True
        # Two collapses in one pass may not create the same edge.
        v, new_key = v[~exists], new_key[~exists]
        order = np.lexsort((self._tie[v], cost[v], new_key))
        v, new_key = v[order], new_key[order]
        bad[v[1:][new_key[1:] == new_key[:-1]]] = True
        return bad

    def _turns_over(self, selected: np.ndarray, target: np.ndarray) -> np.ndarray:
        n = len(self._points)
        chosen = selected[self.triangles]  # at most one corner per triangle
        row, corner = np.nonzero(chosen)
        t = self.triangles[row]
        v = t[np.arange(len(row)), corner]
        stays = ~np.any(t == target[v][:, None], axis=1)
        t, v, corner = t[stays], v[stays], corner[stays]
        old = self._points[t]
        new = old.copy()
        new[np.arange(len(t)), corner] = self._points[target[v]]
        before, after = (np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]) for p in (old, new))
        size_before, size_after = (np.sqrt(np.einsum("ij,ij->i", x, x)) for x in (before, after))
        cosine = np.einsum("ij,ij->i", before, after)
        sides = new - np.roll(new, -1, axis=1)
        quality = 2 * np.sqrt(3) * size_after / np.maximum(np.einsum("tij,tij->t", sides, sides), 1e-300)
        wrong = (cosine <= _MIN_COSINE * size_before * size_after) | (quality < _MIN_QUALITY)
        bad = np.zeros(n, dtype=bool)
        bad[v[wrong]] = True
        return bad
