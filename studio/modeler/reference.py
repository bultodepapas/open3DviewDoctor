# SPDX-License-Identifier: GPL-3.0-or-later
"""Fit a reference shape to what the slices show, and let it fill what lies between them.

A reference is the mean shape of one kind of structure in many people, with the ways in which those
people differed. The fit has three steps:

1. turn, move, scale and vary the mean until its cross-sections match the outlines on the slices;
2. bend it, as little as possible, until they match closely;
3. fill the gaps between the outlines as ``rebuild`` does, and correct that filling by what the same
   filling gets wrong on the fitted shape. On a slice the measured outline is kept exactly. **What a
   slice shows and the reference does not have stays**: the reference says only how a shape like this
   one runs from slice to slice.

numpy only. Lengths are LPS millimetres.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import meshes

#: How far from the fitted surface its distance is known, in mm.
BAND = 7.0
#: Slice intervals over which a part past the edge of the scan forgets the outline it began with.
FADE = 0.5


@dataclass
class Shape:
    """``modes`` are scaled so that a weight of 1 is one standard deviation."""

    mean: np.ndarray
    triangles: np.ndarray
    modes: np.ndarray


def read(path):
    with np.load(path, allow_pickle=False) as d:
        return Shape(
            d["mean"].astype(np.float64), d["triangles"].astype(np.int64), d["modes"].astype(np.float64)
        )


# -- what the slices show --------------------------------------------------------------


def contour_points(piece, outline):
    """Where the outlines cross the lines of the pixel grid: points and outward normals in mm."""
    spots, ways = [], []
    pitch = piece.spacing[:2]
    first, last = piece.scan_ends
    for k in np.flatnonzero(piece.mask.any(axis=(0, 1))):
        if not first <= k <= last:
            continue
        field = np.clip(outline[:, :, k], -50, 50)
        slope = np.stack(np.gradient(field, *pitch), axis=-1)
        for axis in (0, 1):
            a = field[:-1] if axis == 0 else field[:, :-1]
            b = field[1:] if axis == 0 else field[:, 1:]
            i, j = np.nonzero((a > 0) != (b > 0))
            w = a[i, j] / (a[i, j] - b[i, j])
            at = np.column_stack([i, j]).astype(float)
            at[:, axis] += w
            other = (i + 1, j) if axis == 0 else (i, j + 1)
            g = (1 - w)[:, None] * slope[i, j] + w[:, None] * slope[other]
            spots.append(np.column_stack([at, np.full(len(at), k)]))
            ways.append(-g)
    spots, ways = np.concatenate(spots), np.concatenate(ways)
    axes = piece.affine[:3, :2] / pitch
    normal = ways @ axes.T
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
    return piece.to_mm(spots), normal


def _nearest(points, others, block=1500):
    """Index of the closest of ``others`` for every point."""
    centre = others.mean(axis=0)
    a, b = (points - centre).astype(np.float32), (others - centre).astype(np.float32)
    size = np.einsum("ij,ij->i", b, b)
    out = np.empty(len(a), dtype=np.int64)
    for s in range(0, len(a), block):
        out[s : s + block] = (size - 2 * a[s : s + block] @ b.T).argmin(axis=1)
    return out


def _sections(piece, outline, points, pairs, reach):
    """Where the shape's edges cross a slice that shows the structure.

    (first point, second point, weight of the second, way out, distance to move along it)
    """
    index = piece.to_index(points)
    z = index[:, 2]
    a, b = pairs
    low, high = np.minimum(z[a], z[b]), np.maximum(z[a], z[b])
    k = np.ceil(low)
    ok = (k < high) & (high - low < 1.5)
    shown = np.zeros(piece.mask.shape[2] + 2, dtype=bool)
    shown[1:-1] = piece.mask.any(axis=(0, 1))
    k = np.clip(k, -1, piece.mask.shape[2]).astype(int)
    ok &= shown[k + 1]
    a, b, k = a[ok], b[ok], k[ok]
    w = (k - z[a]) / (z[b] - z[a])
    spot = index[a, :2] + w[:, None] * (index[b, :2] - index[a, :2])
    rows, cols = np.clip(np.rint(spot).astype(int), 1, np.array(piece.mask.shape[:2]) - 2).T
    pitch = piece.spacing[:2]
    size = np.array(piece.mask.shape[:2]) - 1.001
    r, c = np.clip(spot[:, 0], 0, size[0]), np.clip(spot[:, 1], 0, size[1])
    i, j = r.astype(int), c.astype(int)
    u, v = r - i, c - j
    value = (1 - u) * ((1 - v) * outline[i, j, k] + v * outline[i, j + 1, k]) + u * (
        (1 - v) * outline[i + 1, j, k] + v * outline[i + 1, j + 1, k]
    )
    gx = (outline[rows + 1, cols, k] - outline[rows - 1, cols, k]) / (2 * pitch[0])
    gy = (outline[rows, cols + 1, k] - outline[rows, cols - 1, k]) / (2 * pitch[1])
    size = np.maximum(np.hypot(gx, gy), 1e-6)
    way = -np.column_stack([gx, gy]) / size[:, None] @ (piece.affine[:3, :2] / pitch).T
    good = np.abs(value) < reach
    return a[good], b[good], w[good], way[good], value[good]


def _past_the_end(piece, points):
    """How far each point has to go back along the slice normal: a slice without the structure ends
    it. (movement in mm, towards the last slice positive)"""
    z = piece.to_index(points)[:, 2]
    shown = np.flatnonzero(piece.mask.any(axis=(0, 1)))
    first, last = piece.scan_ends
    move = np.zeros(len(points))
    if shown[0] > first:
        move = np.maximum(shown[0] - 0.95 - z, 0)
    if shown[-1] < last:
        move = move - np.maximum(z - shown[-1] - 0.95, 0)
    return move * piece.interval_mm


# -- the fit ---------------------------------------------------------------------------


@dataclass
class Fit:
    points: np.ndarray
    turn: np.ndarray
    scale: float
    weights: np.ndarray
    misfit_mm: float
    """Mean distance from the outlines to the shape, after the first step."""
    bent: np.ndarray | None = None
    """How far the second step had to move each point, in mm: where this person differs from every
    shape that the reference can take."""


def _rotation(w):
    angle = np.linalg.norm(w)
    if angle < 1e-12:
        return np.eye(3)
    x, y, z = w / angle
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(angle) * k + (1 - np.cos(angle)) * k @ k


class _Rows:
    """Equations: the point sum(weights * points[corners]) has to move ``by`` along ``way``."""

    def __init__(self, corners, weights, way, by, trust):
        self.corners, self.weights, self.way, self.by, self.trust = corners, weights, way, by, trust


def _equations(piece, outline, seen, points, triangles, pairs, reach, whole=True):
    """``whole``: the outlines hold all of the structure, so that the shape ends where they end."""
    p, n = seen
    normal, _ = meshes.normals(points, triangles)
    near = _nearest(p, points)
    gap = np.einsum("ij,ij->i", p - points[near], normal[near])
    far = np.linalg.norm(p - points[near], axis=1)
    agree = np.einsum("ij,ij->i", normal[near], n)
    ok = (far < 1.5 * reach) & (agree > 0.1) & (np.abs(gap) < reach)
    trust = 1 / (1 + (gap / (0.4 * reach)) ** 2)
    one = np.ones(len(p))
    rows = [_Rows(near[ok, None], one[ok, None], normal[near[ok]], gap[ok], trust[ok])]
    a, b, w, way, value = _sections(piece, outline, points, pairs, reach)
    if len(a):
        share = 0.7 * ok.sum() / len(a)
        t = share / (1 + (value / (0.4 * reach)) ** 2)
        rows.append(_Rows(np.column_stack([a, b]), np.column_stack([1 - w, w]), way, value, t))
    back = _past_the_end(piece, points) if whole else np.zeros(len(points))
    out = np.flatnonzero(back)
    if len(out):
        along = piece.affine[:3, 2] / piece.interval_mm
        t = np.full(len(out), 0.7 * max(ok.sum(), 1) / len(points))
        rows.append(
            _Rows(out[:, None], np.ones((len(out), 1)), np.tile(along, (len(out), 1)), back[out], t)
        )
    return rows, float(far.mean())


def _steps(piece, outline, seen, shape, pairs, state, reaches, used, rho, free_scale=True, whole=True):
    """Gauss-Newton steps for turn, place, scale and the weights of the first ``used`` modes."""
    turn, centre, scale, weights = state
    misfit = np.inf
    for reach in reaches:
        local = shape.mean + np.tensordot(weights, shape.modes, 1)
        points = scale * local @ turn.T + centre
        rows, misfit = _equations(piece, outline, seen, points, shape.triangles, pairs, reach, whole)
        size = 7 + used
        left, right, total = np.zeros((size, size)), np.zeros(size), 0.0
        for r in rows:
            at = np.einsum("nc,ncx->nx", r.weights, points[r.corners]) - centre
            columns = [np.cross(at, r.way), r.way, np.einsum("ij,ij->i", at, r.way)[:, None]]
            if used:
                back = scale * r.way @ turn  # the way out in the frame of the shape
                m = np.einsum("knx,nx->nk", sum(
                    r.weights[:, c, None] * shape.modes[:used][:, r.corners[:, c]]
                    for c in range(r.corners.shape[1])
                ), back)  # fmt: skip
                columns.append(m)
            j = np.column_stack(columns)
            left += (j * r.trust[:, None]).T @ j
            right += j.T @ (r.trust * r.by)
            total += r.trust.sum()
        prior = np.zeros(size)
        prior[6] = total * 25.0  # a scale 10 % off costs as much as half a millimetre everywhere
        prior[7:] = rho * total
        now = np.concatenate([np.zeros(6), [np.log(scale)], weights[:used]])
        if not free_scale:
            prior[6] = 1e12
        left[np.diag_indices(size)] += prior + 1e-6 * total
        x = np.linalg.solve(left, right - prior * now)
        turn = _rotation(x[:3]) @ turn
        centre = centre + x[3:6]
        scale = float(np.clip(scale * np.exp(x[6]), 0.6, 1.6))
        weights = weights.copy()
        weights[:used] = np.clip(weights[:used] + x[7:], -3, 3)
    return (turn, centre, scale, weights), misfit


def _bend(points, triangles, rows, stiff, hold, rounds=80):
    """The smoothest movement of the points that satisfies the equations (conjugate gradients)."""
    start, end = meshes.edges(triangles)
    n = len(points)
    total = sum(r.trust.sum() for r in rows)
    k, h = stiff * total / len(start), hold * total / n

    def apply(d):
        out = h * d
        for c in range(3):
            step = d[start, c] - d[end, c]
            out[:, c] += k * np.bincount(start, step, n)
        for r in rows:
            v = np.einsum("nc,ncx,nx->n", r.weights, d[r.corners], r.way) * r.trust
            for m in range(r.corners.shape[1]):
                for c in range(3):
                    out[:, c] += np.bincount(r.corners[:, m], r.weights[:, m] * v * r.way[:, c], n)
        return out

    rhs = np.zeros((n, 3))
    for r in rows:
        for m in range(r.corners.shape[1]):
            for c in range(3):
                push = r.weights[:, m] * r.trust * r.by * r.way[:, c]
                rhs[:, c] += np.bincount(r.corners[:, m], push, n)
    d = np.zeros((n, 3))
    rest = rhs.copy()
    way, size = rest.copy(), float((rest**2).sum())
    first = size
    for _ in range(rounds):
        if size <= 1e-8 * first or size == 0:
            break
        q = apply(way)
        step = size / float((way * q).sum())
        d += step * way
        rest -= step * q
        new = float((rest**2).sum())
        way, size = rest + new / size * way, new
    return d


def fit(piece, outline, shape, *, modes=12, rho=0.02, bend=True, whole=True):
    """The reference in this person's place and size, with its cross-sections on the outlines.

    ``whole=False``: something may be missing in the outlines. Then the shape is not held back where
    the slices show nothing.
    """
    p, n = contour_points(piece, outline)
    if len(p) < 60:
        raise ValueError("too little of the structure is shown to fit a reference shape")
    if len(p) > 4000:
        pick = np.random.default_rng(0).permutation(len(p))[:4000]
        p, n = p[pick], n[pick]
    pairs = meshes.edges(shape.triangles)
    keep = pairs[0] < pairs[1]
    pairs = pairs[0][keep], pairs[1][keep]
    middle = piece.to_mm(np.argwhere(piece.mask).astype(float)).mean(axis=0)
    # The fit cannot turn the shape by more than about 20 degrees by itself. A spine bends forwards
    # and backwards, so several such tilts are tried and the one that fits best goes on.
    some = np.random.default_rng(1).permutation(len(p))[:800]
    few = p[some], n[some]
    none = np.zeros(len(shape.modes))
    along = piece.affine[:3, 2]
    first, last = piece.scan_ends
    cut = piece.mask[:, :, max(first, 0)].any() or piece.mask[:, :, min(last, piece.mask.shape[2] - 1)].any()
    shifts = (-3, -1.5, 0, 1.5, 3) if cut else (0,)
    tries = []
    for tilt in np.radians([-45, -30, -15, 0, 15, 30, 45]):
        for shift in shifts:
            state = _rotation(np.array([tilt, 0, 0])), middle + shift * along, 1.0, none
            state, _ = _steps(piece, outline, few, shape, pairs, state, (15, 15, 12, 10, 8, 8), 0, rho, whole=whole)
            _, misfit = _steps(piece, outline, few, shape, pairs, state, (8,), 0, rho, whole=whole)
            tries.append((misfit, len(tries), state))
    used = min(modes, len(shape.modes))
    state = min(tries)[2]
    state, _ = _steps(piece, outline, (p, n), shape, pairs, state, (8, 8, 6, 6), min(used, 4), rho, whole=whole)
    state, _ = _steps(piece, outline, (p, n), shape, pairs, state, (6, 5, 5, 4, 4, 4, 4, 4), used, rho, whole=whole)
    turn, centre, scale, weights = state
    points = scale * (shape.mean + np.tensordot(weights, shape.modes, 1)) @ turn.T + centre
    rows, misfit = _equations(piece, outline, (p, n), points, shape.triangles, pairs, 4, whole)
    before = points
    if bend:
        for stiff, reach in ((30, 5), (10, 5), (4, 4), (2, 4), (1, 3), (1, 3)):
            rows, _ = _equations(piece, outline, (p, n), points, shape.triangles, pairs, reach, whole)
            points = points + _bend(points, shape.triangles, rows, stiff, 0.002)
    return Fit(points, turn, scale, weights, misfit, np.linalg.norm(points - before, axis=1))


# -- the fitted shape as a guide between the slices --------------------------------------


def _inside(points, triangles, shape):
    """Which nodes of a unit grid lie in a closed mesh (points in grid units)."""
    p = points - np.array([1.234e-5, 2.718e-5, 0])
    ni, nj, nk = shape
    count = np.zeros((ni, nj, nk + 1), dtype=np.int32)
    c = p[triangles]
    lo = np.maximum(np.ceil(c[:, :, :2].min(axis=1)), 0).astype(int)
    hi = np.minimum(np.floor(c[:, :, :2].max(axis=1)), [ni - 1, nj - 1]).astype(int)
    size = np.maximum(hi - lo + 1, 0)
    many = size[:, 0] * size[:, 1]
    tri = np.repeat(np.arange(len(triangles)), many)
    n = np.arange(len(tri)) - np.repeat(np.cumsum(many) - many, many)
    i, j = lo[tri, 0] + n // np.maximum(size[tri, 1], 1), lo[tri, 1] + n % np.maximum(size[tri, 1], 1)
    a, b, d = c[tri, 0], c[tri, 1], c[tri, 2]
    at = np.column_stack([i, j]).astype(float)

    def cross(u, v):
        return (v[:, 0] - u[:, 0]) * (at[:, 1] - u[:, 1]) - (v[:, 1] - u[:, 1]) * (at[:, 0] - u[:, 0])

    w = np.stack([cross(b, d), cross(d, a), cross(a, b)], axis=1)
    up, down = (w > 0).all(axis=1), (w < 0).all(axis=1)
    ok = up | down
    w = w[ok]
    z = (w * np.stack([a[ok, 2], b[ok, 2], d[ok, 2]], axis=1)).sum(axis=1) / w.sum(axis=1)
    k = np.clip(np.ceil(z), 0, nk).astype(int)
    np.add.at(count, (i[ok], j[ok], k), np.where(up[ok], -1, 1))
    return np.cumsum(count, axis=2)[:, :, :nk] > 0


def _to_triangles(points, corners):
    """Distance from each point to its own triangle."""
    a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
    ab, ac, ap = b - a, c - a, points - a
    n = np.cross(ab, ac)
    size = np.maximum(np.einsum("ij,ij->i", n, n), 1e-18)
    v = np.einsum("ij,ij->i", np.cross(ap, ac), n) / size
    w = np.einsum("ij,ij->i", np.cross(ab, ap), n) / size
    flat = np.abs(np.einsum("ij,ij->i", ap, n)) / np.sqrt(size)
    within = (v >= 0) & (w >= 0) & (v + w <= 1)
    best = np.full(len(points), np.inf)
    for p, q in ((a, b), (b, c), (c, a)):
        d = q - p
        t = np.clip(np.einsum("ij,ij->i", points - p, d) / np.maximum(np.einsum("ij,ij->i", d, d), 1e-18), 0, 1)
        best = np.minimum(best, np.linalg.norm(points - p - t[:, None] * d, axis=1))
    return np.where(within, flat, best)


def distance_to(places, points, triangles, first=None):
    """Distance in mm from each place to the triangles around the nearest corner of a surface.
    ``first``: that corner, where it is known already."""
    first = _nearest(places, points) if first is None else first
    order = np.argsort(triangles.ravel(), kind="stable")
    owner = triangles.ravel()[order]
    begin = np.searchsorted(owner, np.arange(len(points) + 1))
    valence = np.diff(begin)
    d = np.full(len(places), np.inf)
    for n in range(int(valence.max())):
        ok = np.flatnonzero(valence[first] > n)
        tri = order[begin[first[ok]] + n] // 3
        d[ok] = np.minimum(d[ok], _to_triangles(places[ok], points[triangles[tri]]))
    return d


def distance_field(points, triangles, low, shape, step):
    """Signed distance in mm on an even grid of LPS-aligned nodes, positive inside, cut at BAND."""
    inside = _inside((points - low) / step, triangles, shape)
    # The points of the surface mark the nodes near it; only those need a distance.
    near = np.zeros(shape, dtype=bool)
    centre = points[triangles].mean(axis=1)
    marks = np.rint((np.concatenate([points, centre]) - low) / step).astype(int)
    marks = marks[((marks >= 0) & (marks < shape)).all(axis=1)]
    near[tuple(marks.T)] = True
    for _ in range(int(np.ceil(BAND / step)) + 1):
        grown = near.copy()
        for axis in range(3):
            for way in (1, -1):
                moved = np.roll(near, way, axis)
                edge = [slice(None)] * 3
                edge[axis] = 0 if way == 1 else -1
                moved[tuple(edge)] = False
                grown |= moved
        near = grown
    nodes = np.argwhere(near)
    places = low + nodes * step
    d = distance_to(places, points, triangles)
    out = np.full(shape, BAND)
    out[tuple(nodes.T)] = np.minimum(d, BAND)
    return np.where(inside, out, -out)


def _trilinear(field, index):
    top = np.array(field.shape) - 1.001
    at = np.clip(index, 0, top)
    i = at.astype(int)
    f = at - i
    out = 0.0
    for c in range(8):
        bit = np.array([c >> 2 & 1, c >> 1 & 1, c & 1])
        w = np.prod(np.where(bit, f, 1 - f), axis=-1)
        n = i + bit
        out = out + w * field[n[..., 0], n[..., 1], n[..., 2]]
    return out


def _outline_distance(field, pitch, limit):
    """Distance in mm to the zero line of a 2D field, positive where the field is, cut at ``limit``."""
    inside = field > 0
    out = np.where(inside, limit, -limit).astype(np.float64)
    spots = []
    for axis in (0, 1):
        a = field[:-1] if axis == 0 else field[:, :-1]
        b = field[1:] if axis == 0 else field[:, 1:]
        i, j = np.nonzero((a > 0) != (b > 0))
        at = np.column_stack([i, j]).astype(float)
        at[:, axis] += a[i, j] / (a[i, j] - b[i, j])
        spots.append(at)
    spots = np.concatenate(spots) * pitch
    if not len(spots):
        return out
    # Only pixels that can lie within the limit are asked.
    low = np.maximum((spots.min(axis=0) - limit) / pitch, 0).astype(int)
    high = np.minimum((spots.max(axis=0) + limit) / pitch + 2, field.shape).astype(int)
    box = np.stack(np.meshgrid(*(np.arange(p, q) for p, q in zip(low, high, strict=True)), indexing="ij"), -1)
    places = box.reshape(-1, 2) * pitch
    centre = spots.mean(axis=0)
    p, q = (places - centre).astype(np.float32), (spots - centre).astype(np.float32)
    size, far = np.einsum("ij,ij->i", q, q), np.empty(len(p))
    for start in range(0, len(p), 8000):
        some = p[start : start + 8000]
        d = np.einsum("ij,ij->i", some, some)[:, None] + size - 2 * some @ q.T
        far[start : start + 8000] = d.min(axis=1)
    d = np.minimum(np.sqrt(np.maximum(far, 0)), limit).reshape(box.shape[:2])
    part = tuple(slice(p, q) for p, q in zip(low, high, strict=True))
    out[part] = np.where(inside[part], d, -d)
    return out


def _between(value, k, t, low, high):
    """A smooth curve through four slices, as the pipeline fills its gaps."""
    before, a, b, after = (value(int(np.clip(k + n, low, high))) for n in (-1, 0, 1, 2))
    return 0.5 * (
        2 * a + (b - before) * t + (2 * before - 5 * a + 4 * b - after) * t**2
        + (3 * a - before - 3 * b + after) * t**3
    )


class _Guide:
    """The fitted shape's own outline at any height, as a distance within the slice."""

    def __init__(self, piece, points, triangles, limit):
        self.piece, self.limit = piece, limit
        self.low = points.min(axis=0) - BAND - 2
        shape = tuple(np.ceil(points.max(axis=0) + BAND + 2 - self.low).astype(int) + 1)
        self.solid = distance_field(points, triangles, self.low, shape, 1.0)
        ni, nj, _ = piece.mask.shape
        ij = np.meshgrid(np.arange(ni), np.arange(nj), indexing="ij")
        self.ij = np.stack(ij, axis=-1).astype(float)
        self.known = {}

    def at(self, z):
        ni, nj = self.ij.shape[:2]
        at = np.concatenate([self.ij, np.full((ni, nj, 1), z)], axis=-1)
        place = self.piece.to_mm(at.reshape(-1, 3)) - self.low
        value = _trilinear(self.solid, place)
        value[((place < 0) | (place > np.array(self.solid.shape) - 1)).any(axis=1)] = -BAND
        return _outline_distance(value.reshape(ni, nj), self.piece.spacing[:2], self.limit)

    def at_slice(self, k):
        if k not in self.known:
            self.known[k] = self.at(k)
        return self.known[k]


def _closed(layers, places):
    """The layers as one field that is empty at its rim, and its matrix to the box."""
    field = np.stack(layers, axis=2)
    edge = np.ones(field.shape[:2], dtype=bool)
    edge[1:-1, 1:-1] = False
    field[edge] = np.minimum(field[edge], -1e-3)
    field = np.concatenate([-np.abs(field[:, :, :1]), field, -np.abs(field[:, :, -1:])], axis=2)
    field[:, :, 0] = np.minimum(field[:, :, 0], -1e-3)
    field[:, :, -1] = np.minimum(field[:, :, -1], -1e-3)
    step = places[1] - places[0]
    to_box = np.eye(4)
    to_box[2, 2] = step
    to_box[2, 3] = places[0] - step
    return field, to_box


class _Unlike:
    """How far the shape had to be bent near any place, in mm: the value of its nearest point."""

    def __init__(self, guide, points, bent):
        self.guide, step = guide, 2.0  # mm: it changes slowly
        shape = tuple(np.ceil(np.array(guide.solid.shape) / step).astype(int) + 1)
        nodes = np.stack(np.meshgrid(*map(np.arange, shape), indexing="ij"), axis=-1).reshape(-1, 3)
        near = _nearest(guide.low + nodes * step, points)
        self.field, self.step = bent[near].reshape(shape), step

    def at(self, z):
        ni, nj = self.guide.ij.shape[:2]
        at = np.concatenate([self.guide.ij, np.full((ni, nj, 1), z)], axis=-1)
        place = (self.guide.piece.to_mm(at.reshape(-1, 3)) - self.guide.low) / self.step
        return _trilinear(self.field, place).reshape(ni, nj)


def guided_field(piece, outline, points, triangles, *, limit, share, tolerance, step_mm,
                 cap=None, bent=None, bent_mm=1.0):
    """The distance field of the new surface on the box's own pixels, and its matrix to the box.

    The gap between two slices is filled as the pipeline fills it, from the outlines. Then the same
    is done to the fitted shape: it is cut at the same slices and filled in the same way. What that
    filling gets wrong about the fitted shape is known, and ``share`` of it is taken as the
    correction for the person's own surface: all of it where the fitted shape lies on the outlines
    of both slices, and less the further it is from them there (``tolerance``, in mm).

    So on a slice the field is that of the measured outline, whatever the fitted shape looks like;
    with ``share`` 0 it is the pipeline's filling; and what a slice shows and the fitted shape does
    not have stays, because the correction holds only differences within the fitted shape.

    ``cap``: the most, in mm, that the correction may move the filling anywhere. ``bent``: how far
    each point of the shape had to be bent to meet the outlines; the correction fades out where that
    is more than about ``bent_mm``.
    """
    guide = _Guide(piece, points, triangles, limit)
    unlike = None if bent is None else _Unlike(guide, points, bent)
    first, last = piece.scan_ends
    shown = np.flatnonzero(piece.mask.any(axis=(0, 1)))

    def measured(k):
        return np.clip(outline[:, :, k], -limit, limit)

    def off_at(k):
        """How far the fitted shape is from what slice ``k`` shows, place by place."""
        return measured(k) - guide.at_slice(k)

    count = max(int(np.ceil(piece.interval_mm / step_mm)), 1)
    count += 1 - count % 2
    from_k, to_k = max(shown[0] - 1, first), min(shown[-1] + 1, last)
    layers, places = [], []
    for number in range((to_k - from_k + 1) * count):
        z = from_k + (number + 0.5) / count - 0.5
        k = int(np.floor(z + 1e-9))
        t = float(z - k)
        value = _between(measured, k, t, from_k, to_k)
        if share and min(t, 1 - t) > 1e-6:
            a, b = (int(np.clip(k + n, from_k, to_k)) for n in (0, 1))
            trust = np.exp(-0.5 * (off_at(a) ** 2 + off_at(b) ** 2) / tolerance**2)
            correction = guide.at(z) - _between(guide.at_slice, k, t, from_k, to_k)
            if unlike is not None:
                trust = trust * np.exp(-0.5 * (unlike.at(z) / bent_mm) ** 2)
            change = share * trust * correction
            value = value + (change if cap is None else np.clip(change, -cap, cap))
        layers.append(value)
        places.append(z)
    return _closed(layers, places)


def continued_field(piece, outline, points, triangles, *, end, length_mm, limit, step_mm):
    """What a whole surface has past one end of the scan, and nothing within the scan.

    It starts at the outer face of the end slice with the outline of that slice, as the model ends
    there. How far that outline is from the whole surface at the face fades out over ``FADE`` slice
    intervals.
    """
    guide = _Guide(piece, points, triangles, limit)
    k = piece.scan_ends[0] if end == "first" else piece.scan_ends[1]
    off = np.clip(outline[:, :, k], -limit, limit) - guide.at(k - 0.5 if end == "first" else k + 0.5)
    gap = piece.interval_mm
    count = max(int(np.ceil(length_mm / step_mm)), 2)
    layers = []
    for number in range(count + 1):
        away = number / count * length_mm
        z = k - 0.5 - away / gap if end == "first" else k + 0.5 + away / gap
        layers.append(guide.at(z) + np.exp(-((away / (FADE * gap)) ** 2)) * off)
    return np.stack(layers, axis=2), length_mm / count
