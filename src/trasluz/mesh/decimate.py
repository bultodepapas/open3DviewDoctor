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
distance. ``levels.py`` measures the largest distance afterwards and enforces it: it
takes back collapses (``Decimator.undo``) where the result is too far away.
"""

from __future__ import annotations

import copy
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
#: Above this share of points to look at again, a pass looks at the whole surface at once.
_MOST = 0.3
#: Edges per job: few enough that what a job works with stays in the processor's cache.
_PART = 30_000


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


def _slices(length: int, size: int = 200_000) -> list[slice]:
    """Parts of an array for several threads. The same parts for any number of threads."""
    cut = np.linspace(0, length, length // size + 2).astype(int)
    return [slice(int(a), int(b)) for a, b in pairwise(cut)]


def _edges(triangles: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Sorted keys (low * n + high) of all distinct edges, and triangles per edge."""
    parts = _slices(len(triangles))
    borders = np.linspace(0, n * n, len(parts) + 1)[1:-1].astype(np.int64)

    def sort(rows: slice) -> list[np.ndarray]:
        a, b, c = triangles[rows].T
        key = np.concatenate(
            [np.minimum(p, q) * n + np.maximum(p, q) for p, q in ((a, b), (b, c), (c, a))]
        )
        key.sort()
        return np.split(key, np.searchsorted(key, borders))

    def count(pieces: tuple[np.ndarray, ...]) -> tuple[np.ndarray, np.ndarray]:
        key = np.concatenate(pieces)
        if len(pieces) > 1:
            key.sort()
        first = np.flatnonzero(np.concatenate([[True], key[1:] != key[:-1]])[: len(key)])
        return key[first], np.diff(np.append(first, len(key)))

    # Equal keys fall between the same borders, so each stretch of keys stands alone.
    stretches = in_threads(count, zip(*in_threads(sort, parts), strict=True))
    keys, counts = zip(*stretches, strict=True)
    return np.concatenate(keys), np.concatenate(counts)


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
    mix = hash_numbers(sides[:, 0]) + hash_numbers(sides[:, 1])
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


def hash_numbers(values: np.ndarray) -> np.ndarray:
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

    def mean_squares(self, a: np.ndarray, b: np.ndarray, points: np.ndarray):
        """Mean squared distance if ``a`` moves onto ``b``, and if ``b`` moves onto ``a``."""
        q = (self.terms.take(a, axis=0) + self.terms.take(b, axis=0)).T
        weight = np.maximum(self.weight.take(a) + self.weight.take(b), 1e-300)

        def at(target: np.ndarray) -> np.ndarray:
            x, y, z = points.take(target, axis=0).T
            value = (
                x * (q[0] * x + q[1] * y + q[2] * z + q[3])
                + y * (q[4] * y + q[5] * z + q[6])
                + z * (q[7] * z + q[8])
                + q[9]
            )
            return np.maximum(value, 0) / weight

        return at(b), at(a)

    def copy(self) -> _Quadrics:
        other = copy.copy(self)
        other.terms, other.weight = self.terms.copy(), self.weight.copy()
        return other

    def keep(self, used: np.ndarray) -> None:
        self.terms, self.weight = self.terms[used], self.weight[used]

    def merge(self, removed: np.ndarray, target: np.ndarray) -> None:
        np.add.at(self.terms, target, self.terms[removed])
        np.add.at(self.weight, target, self.weight[removed])


@dataclass(frozen=True)
class _Pass:
    """What one pass did, in the numbering at the start of the run."""

    removed: np.ndarray
    target: np.ndarray
    cost: np.ndarray
    rows: np.ndarray
    """Triangles that had a removed point as a corner."""
    by: np.ndarray
    """For each of ``rows``: position in ``removed`` of the point it had."""


class Decimator:
    """Keeps its state between calls, so that a coarser level continues from a finer one.

    A pass looks only at the points whose surroundings changed in the pass before it, and
    at their neighbours: every other point would decide what it decided then. Late passes,
    where little is left to do, therefore cost little.

    The collapses of the last run are remembered. ``undo`` takes back those that went too
    far in some places, and leaves every other triangle exactly as it is.
    """

    def __init__(self, surface: SurfaceComplex) -> None:
        self._original = surface.points
        self._ids = np.arange(len(surface.points))  # number of each kept point in the input
        # Row by row in memory: ``take`` copies the whole of any other array first.
        self._points = np.ascontiguousarray(surface.points - surface.points.mean(axis=0))
        self._triangles = np.ascontiguousarray(surface.triangles.astype(np.int64))
        self._sides, self._voxels = surface.sides, surface.voxels
        self._fixed = fixed_points(surface)
        self._quadrics = _Quadrics(self._points, self._triangles)
        self._tie = hash_numbers(np.arange(len(surface.points)))
        self._alive = np.ones(len(surface.triangles), dtype=bool)
        self._begin()

    def _begin(self) -> None:
        """Start a run: as if no move had ever been weighed, with nothing to undo."""
        n = len(self._points)
        self._refused = np.full((n, _MEMORY), -1, dtype=np.int32)
        self._tries = np.zeros(n, dtype=np.int32)  # refused moves since then
        self._target = np.full(n, -1, dtype=np.int64)  # cheapest allowed neighbour, or -1
        self._cost = np.full(n, np.inf)
        self._on_seam = np.zeros(n, dtype=bool)
        self._stale = np.ones(n, dtype=bool)  # the three above must be worked out again
        self._number, self._row = np.arange(n), np.arange(len(self._triangles))
        self._start, self._passes = None, []
        self._drop_unused()
        self._start = copy.copy(self)
        self._start._triangles = self._triangles.copy()
        self._start._quadrics = self._quadrics.copy()
        self._number = np.arange(len(self._points))  # of each point at the start of the run
        self._row = np.arange(len(self._triangles))  # of each triangle at the start of the run

    def surface(self) -> SurfaceComplex:
        """The current surface, with the point numbers of the input."""
        keep = self._alive
        return SurfaceComplex(
            self._original,
            self._ids[self._triangles[keep]],
            self._sides[keep],
            self._voxels[keep],
        )

    def _drop_unused(self) -> None:
        """Forget collapsed triangles and removed points. The order of the others stays."""
        keep = self._alive
        self._triangles = self._triangles[keep]
        self._sides, self._voxels = self._sides[keep], self._voxels[keep]
        self._row = self._row[keep]
        self._alive = np.ones(len(self._triangles), dtype=bool)
        used = np.zeros(len(self._points), dtype=bool)
        used[self._triangles.ravel()] = True
        number = np.cumsum(used) - 1
        self._triangles = number[self._triangles]
        for name in (
            "_ids", "_points", "_fixed", "_tie", "_tries", "_cost", "_on_seam", "_stale", "_number"
        ):  # fmt: skip
            setattr(self, name, getattr(self, name)[used])
        old = self._refused[used]
        self._refused = np.where((old >= 0) & used[old], number[old], -1).astype(np.int32)
        old = self._target[used]
        self._target = np.where((old >= 0) & used[old], number[old], -1)
        self._quadrics.keep(used)

    def run(self, tolerance_mm: np.ndarray | float, max_passes: int = 300) -> None:
        """Collapse until nothing more fits ``tolerance_mm`` (one value, or one per input point)."""
        wanted = np.asarray(tolerance_mm, float) ** 2
        self._allowed = np.broadcast_to(wanted, len(self._original))
        self._begin()
        tolerance = self._allowed[self._ids]
        alive = len(self._triangles)
        slow = 0
        for _ in range(max_passes):
            if alive < 0.8 * len(self._triangles):
                self._drop_unused()
                tolerance = self._allowed[self._ids]
            gone = self._one_pass(tolerance)
            if gone is None:
                return
            slow = slow + 1 if gone < 0.001 * alive else 0
            alive -= gone
            if slow == 6:
                return

    def undo(self, tolerance_mm: np.ndarray) -> None:
        """Take back the collapses of the last run that a lower tolerance would have refused.

        ``tolerance_mm``: one value per input point; only points where it is lower than in
        the run matter. A later collapse that changed a triangle of one taken back was made
        on ground that no longer exists, so it is taken back too. The others stand: two
        collapses that share no triangle give the same surface in either order.
        """
        start = self._start
        wanted = np.asarray(tolerance_mm, float) ** 2
        lowered = (wanted < self._allowed)[start._ids]
        allowed = wanted[start._ids]
        undone = np.zeros(len(start._triangles), dtype=bool)  # triangles as they were before
        kept = []
        for p in self._passes:
            v, u = p.removed, p.target
            back = (lowered[v] | lowered[u]) & (p.cost > np.minimum(allowed[v], allowed[u]))
            back[p.by[undone[p.rows]]] = True
            undone[p.rows[back[p.by]]] = True
            stays, number = ~back, np.cumsum(~back) - 1
            rows = stays[p.by]
            kept.append(_Pass(v[stays], u[stays], p.cost[stays], p.rows[rows], number[p.by[rows]]))
        self._passes = kept
        # Every remaining point stands for the points moved onto it, directly or by steps.
        moved_to = np.arange(len(start._points))
        for p in reversed(kept):
            moved_to[p.removed] = moved_to[p.target]
        for name in ("_ids", "_points", "_fixed", "_tie", "_sides", "_voxels"):
            setattr(self, name, getattr(start, name))
        t = self._triangles = moved_to[start._triangles]
        self._alive = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 2] != t[:, 0])
        self._quadrics = start._quadrics.copy()
        gone = np.flatnonzero(moved_to != np.arange(len(moved_to)))
        self._quadrics.merge(gone, moved_to[gone])

    def _around(self, chosen: np.ndarray) -> np.ndarray:
        """Row numbers of the triangles with a corner in ``chosen`` (boolean, one per point)."""

        def part(rows: slice) -> np.ndarray:
            a, b, c = (chosen.take(self._triangles[rows, k]) for k in range(3))
            hit = (a | b | c) & self._alive[rows]
            return np.flatnonzero(hit) + rows.start

        return np.concatenate(in_threads(part, _slices(len(self._triangles))))

    def _one_pass(self, tolerance: np.ndarray) -> int | None:
        """One set of collapses. Number of triangles removed, or None if there was none to try."""
        n = len(self._points)
        stale = self._stale
        whole = np.count_nonzero(stale) > _MOST * n
        if whole:
            ring, rows = np.ones(n, dtype=bool), np.flatnonzero(self._alive)
        else:
            ring = stale.copy()
            ring[self._triangles.take(self._around(stale), axis=0)] = True
            rows = self._around(ring)
        if not len(rows):
            return None
        key, count = _edges(self._triangles.take(rows, axis=0), n)
        low, high = key // n, key % n
        self._choose(low, high, count != 2, stale, tolerance)
        self._stale = np.zeros(n, dtype=bool)

        target, cost = self._target, self._cost
        a, b = cost[low], cost[high]
        first_wins = (a < b) | ((a == b) & (self._tie[low] < self._tie[high]))
        beaten = np.zeros(n, dtype=bool)
        beaten[high[first_wins]] = True
        beaten[low[~first_wins]] = True
        selected = ring & (target >= 0) & ~beaten
        chosen = np.flatnonzero(selected)
        if not len(chosen):
            return None
        if not whole:  # the edges around the targets are needed too
            wide = selected.copy()
            wide[target[chosen]] = True
            rows = self._around(wide)
            key, count = _edges(self._triangles.take(rows, axis=0), n)
        bad = self._breaks_topology(key, count, selected)
        near = self._triangles.take(rows, axis=0)
        inside = selected.take(near).any(axis=1)
        rows, near = rows[inside], near.compress(inside, axis=0)  # one selected corner each
        bad |= self._turns_over(near, selected & ~bad)
        again = chosen[bad[chosen]]
        self._refused[again, self._tries[again] % _MEMORY] = target[again]
        self._tries[again] += 1
        self._stale[again] = True

        removed = chosen[~bad[chosen]]
        onto = target[removed]
        self._quadrics.merge(removed, onto)
        place = np.zeros(n, dtype=np.int64)
        place[removed] = np.arange(len(removed))
        move = np.arange(n)
        move[removed] = onto
        t = move[near]
        changed = np.any(t != near, axis=1)
        rows, t, near = rows[changed], t[changed], near[changed]
        had = near[np.arange(len(near)), np.argmax(t != near, axis=1)]
        number = self._number
        self._passes.append(
            _Pass(
                number[removed],
                number[onto],
                cost[removed],
                self._row[rows],
                place[had],
            )
        )
        target[removed] = -1  # they are no longer there to be moved
        self._triangles[rows] = t
        gone = (t[:, 0] == t[:, 1]) | (t[:, 1] == t[:, 2]) | (t[:, 2] == t[:, 0])
        self._alive[rows[gone]] = False
        # Their surroundings changed: what was refused is worth trying again.
        touched = np.zeros(n, dtype=bool)
        touched[t.ravel()] = True
        tried = touched & (self._tries > 0)
        self._refused[tried] = -1
        self._tries[tried] = 0
        self._stale |= touched
        # A move onto a point that now stands for more triangles costs something else.
        heavier = np.zeros(n, dtype=bool)
        heavier[onto] = True
        self._stale[self._triangles.take(self._around(heavier), axis=0)] = True
        return int(np.count_nonzero(gone))

    def _choose(self, low, high, seam_edge, stale, tolerance) -> None:
        """For each stale point: the cheapest allowed neighbour to move onto, and its cost."""
        self._on_seam[stale] = False
        for end in (low, high):
            at = end[seam_edge]
            self._on_seam[at[stale[at]]] = True

        allowed = stale & ~self._fixed
        inside = allowed & ~self._on_seam  # may move along any edge, not only along a seam

        def may_move(v: np.ndarray, u: np.ndarray, seam: np.ndarray) -> np.ndarray:
            ok = np.where(seam, allowed.take(v), inside.take(v))
            again = np.flatnonzero(ok & (self._tries.take(v) > 0))
            refused = self._refused.take(v[again], axis=0) == u[again, None]
            ok[again[refused.any(axis=1)]] = False
            return ok

        def rate(rows: slice):
            """Allowed moves along one part of the edges, in both directions."""
            a, b, seam = low[rows], high[rows], seam_edge[rows]
            onto_b, onto_a = may_move(a, b, seam), may_move(b, a, seam)
            some = np.flatnonzero(onto_b | onto_a)
            a, b, onto_b, onto_a = a[some], b[some], onto_b[some], onto_a[some]
            limit = np.minimum(tolerance.take(a), tolerance.take(b))
            step = self._points.take(a, axis=0) - self._points.take(b, axis=0)
            extra = _LENGTH_WEIGHT * np.einsum("ij,ij->i", step, step)
            error_b, error_a = self._quadrics.mean_squares(a, b, self._points)
            onto_b &= error_b <= limit
            onto_a &= error_a <= limit
            return (
                np.concatenate([a[onto_b], b[onto_a]]),
                np.concatenate([b[onto_b], a[onto_a]]),
                np.concatenate([(error_b + extra)[onto_b], (error_a + extra)[onto_a]]),
            )

        parts = in_threads(rate, _slices(len(low), _PART))
        v, u, cost = (np.concatenate([p[k] for p in parts]) for k in range(3))
        self._cost[stale], self._target[stale] = np.inf, -1
        np.minimum.at(self._cost, v, cost)
        cheapest = cost == self._cost[v]
        np.maximum.at(self._target, v[cheapest], u[cheapest])  # equal costs: the higher number

    def _breaks_topology(self, key, count, selected) -> np.ndarray:
        n = len(self._points)
        low, high, seam_edge = key // n, key % n, count != 2
        a, b = selected[low], selected[high]  # never both: neighbours are not selected together
        v = np.concatenate([low[a], high[b]])
        w = np.concatenate([high[a], low[b]])
        edge_count = np.concatenate([count[a], count[b]])
        edge_seam = np.concatenate([seam_edge[a], seam_edge[b]])
        u = self._target[v]
        own = w == u
        on_edge = np.zeros(n, dtype=np.int64)
        on_edge[v[own]] = edge_count[own]
        valence = np.bincount(v, minlength=n)
        bad = (valence <= 3) & ~self._on_seam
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
        order = np.lexsort((self._tie[v], self._cost[v], new_key))
        v, new_key = v[order], new_key[order]
        bad[v[1:][new_key[1:] == new_key[:-1]]] = True
        return bad

    def _turns_over(self, triangles: np.ndarray, selected: np.ndarray) -> np.ndarray:
        n, target = len(self._points), self._target
        row, corner = np.nonzero(selected[triangles])
        t = triangles[row]
        v = t[np.arange(len(row)), corner]
        stays = ~np.any(t == target[v][:, None], axis=1)
        t, v, corner = t[stays], v[stays], corner[stays]
        old = self._points.take(t, axis=0)
        new = old.copy()
        new[np.arange(len(t)), corner] = self._points[target[v]]
        before, after = (np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]) for p in (old, new))
        size_before, size_after = (np.sqrt(np.einsum("ij,ij->i", x, x)) for x in (before, after))
        cosine = np.einsum("ij,ij->i", before, after)
        sides = new - np.roll(new, -1, axis=1)
        quality = (
            2 * np.sqrt(3) * size_after / np.maximum(np.einsum("tij,tij->t", sides, sides), 1e-300)
        )
        wrong = (cosine <= _MIN_COSINE * size_before * size_after) | (quality < _MIN_QUALITY)
        bad = np.zeros(n, dtype=bool)
        bad[v[wrong]] = True
        return bad
