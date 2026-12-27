# SPDX-License-Identifier: GPL-3.0-or-later
"""Meshes and scalar fields as numpy arrays. No bpy, so it runs and is tested without Blender.

Points are patient LPS millimetres, triangles run counter-clockwise seen from outside.
"""

from __future__ import annotations

import numpy as np


def signed_volume(points, triangles):
    p = points - points.mean(axis=0)
    a, b, c = (p[triangles[:, n]] for n in range(3))
    return float(np.einsum("ij,ij->", a, np.cross(b, c)) / 6)


def outward(points, triangles):
    """Turn every triangle around if the surface faces inwards as a whole."""
    return triangles if signed_volume(points, triangles) >= 0 else triangles[:, ::-1]


def normals(points, triangles):
    """Unit normal per point, weighted by area, and the area each point stands for."""
    corners = points[triangles]
    area = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]) / 2
    total = np.stack(
        [np.bincount(triangles.ravel(), np.repeat(area[:, c], 3), len(points)) for c in range(3)], 1
    )
    size = np.linalg.norm(area, axis=1)
    share = np.bincount(triangles.ravel(), np.repeat(size / 3, 3), len(points))
    return total / np.maximum(np.linalg.norm(total, axis=1, keepdims=True), 1e-12), share


def edges(triangles):
    """Every edge in both directions, once each."""
    a, b = triangles.ravel(), np.roll(triangles, -1, axis=1).ravel()
    n = int(triangles.max()) + 1
    codes = np.unique(np.concatenate([a * n + b, b * n + a]))
    return codes // n, codes % n


def neighbour_mean(values, start, end, count):
    return np.stack(
        [np.bincount(start, values[end, c], len(values)) for c in range(3)], axis=1
    ) / np.maximum(count, 1)[:, None]


def shells(points, triangles):
    """Which connected surface each triangle belongs to, numbered from 0."""
    name = np.arange(len(points))
    a, b = edges(triangles)
    while True:
        low = name.copy()
        np.minimum.at(low, a, name[b])
        low = low[low]
        if np.array_equal(low, name):
            break
        name = low
    _, of = np.unique(name[triangles[:, 0]], return_inverse=True)
    return of


def compact(points, triangles):
    used, triangles = np.unique(triangles, return_inverse=True)
    return points[used], triangles.reshape(-1, 3)


# -- a closed surface from a scalar field -------------------------------------------

_CORNERS = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
_CUBE_EDGES = [
    (a, b) for a in range(8) for b in range(8) if a < b and abs(_CORNERS[a] - _CORNERS[b]).sum() == 1
]


def _group_table():
    """For each of the 256 cases and 8 corners: which connected inside group the corner is in."""
    table = np.zeros((256, 8), dtype=np.int64)
    for case in range(256):
        group = list(range(8))
        for _ in range(8):
            for a, b in _CUBE_EDGES:
                if case >> a & 1 and case >> b & 1:
                    group[a] = group[b] = min(group[a], group[b])
        table[case] = group
    return table


_GROUP = _group_table()


def _part_ways(field):
    """Fill single outside corners where two sheets would meet along an edge.

    On a face with two opposite inside corners, the two cells beside it may both join them; the
    surface would then touch itself along a line. Making one outside corner just inside removes
    the pinch. It changes the shape by less than one cell.
    """
    field = field.copy()
    for _ in range(50):
        inside = field > 0
        case = _cases(inside)
        changed = False
        for axis in range(3):
            u, v = (a for a in range(3) if a != axis)

            def at(du, dv, axis=axis, u=u, v=v):
                offset = [0, 0, 0]
                offset[u], offset[v] = du, dv
                return tuple(slice(o, field.shape[n] - (n != axis) + o) for n, o in enumerate(offset))

            c00, c11, c10, c01 = (inside[at(*d)] for d in ((0, 0), (1, 1), (1, 0), (0, 1)))
            for one, two, flip in (
                ((0, 0), (1, 1), (c00 & c11 & ~c10 & ~c01)),
                ((1, 0), (0, 1), (c10 & c01 & ~c00 & ~c11)),
            ):
                spots = np.argwhere(flip)
                if not len(spots):
                    continue
                joined = np.ones(len(spots), dtype=bool)
                for side in (0, 1):  # the cell before the face and the one after it
                    cell = spots.copy()
                    cell[:, axis] += side - 1
                    ok = (cell[:, axis] >= 0) & (cell[:, axis] < field.shape[axis] - 1)
                    same = np.zeros(len(spots), dtype=bool)
                    corner = []
                    for d in (one, two):
                        c = np.zeros(3, dtype=int)
                        c[axis], c[u], c[v] = 1 - side, d[0], d[1]
                        corner.append(c[0] * 4 + c[1] * 2 + c[2])
                    g = _GROUP[case[tuple(cell[ok].T)]]
                    same[ok] = g[:, corner[0]] == g[:, corner[1]]
                    joined &= same
                for spot in spots[joined]:
                    fill = spot.copy()
                    other = (1, 0) if one == (0, 0) else (0, 0)
                    fill[u] += other[0]
                    fill[v] += other[1]
                    field[tuple(fill)] = 1e-3
                    changed = True
        if not changed:
            return field
    raise ValueError("the shape is too ragged to close")


def _cases(inside):
    case = np.zeros(tuple(n - 1 for n in inside.shape), dtype=np.int64)
    for bit, (i, j, k) in enumerate(_CORNERS):
        n = inside.shape
        case |= inside[i : n[0] - 1 + i, j : n[1] - 1 + j, k : n[2] - 1 + k].astype(np.int64) << bit
    return case


def surface_of(field):
    """Closed triangles where ``field`` changes from positive (inside) to negative.

    Surface nets: one point per connected inside group of a cell, at the mean of its crossings.
    Points are in index units of the field. The outermost layer must be negative.
    """
    field = np.where(field == 0, -1e-6, field).astype(np.float64)
    border = np.ones(field.shape, dtype=bool)
    border[1:-1, 1:-1, 1:-1] = False
    if (field[border] > 0).any():
        raise ValueError("the shape reaches the border of its box")
    if not (field > 0).any():
        raise ValueError("nothing is left of the shape")
    field = _part_ways(field)
    inside = field > 0
    case = _cases(inside)
    shape = np.array(case.shape)
    active = np.flatnonzero((case > 0) & (case < 255))
    cell = np.column_stack(np.unravel_index(active, case.shape))
    kind = case.ravel()[active]
    total = np.zeros((len(active) * 8, 3))
    count = np.zeros(len(active) * 8)
    for a, b in _CUBE_EDGES:
        has = (kind >> a & 1) != (kind >> b & 1)
        rows = np.flatnonzero(has)
        fa = field[tuple((cell[rows] + _CORNERS[a]).T)]
        fb = field[tuple((cell[rows] + _CORNERS[b]).T)]
        w = fa / (fa - fb)
        spot = cell[rows] + _CORNERS[a] + w[:, None] * (_CORNERS[b] - _CORNERS[a])
        corner = np.where(fa > 0, a, b)
        slot = rows * 8 + _GROUP[kind[rows], corner]
        for c in range(3):
            total[:, c] += np.bincount(slot, spot[:, c], len(total))
        count += np.bincount(slot, minlength=len(count))
    used = np.flatnonzero(count)
    points = total[used] / count[used, None]
    number = np.full(len(count), -1)
    number[used] = np.arange(len(used))
    row_of = np.full(case.size, -1)
    row_of[active] = np.arange(len(active))

    quads = []
    for axis in range(3):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        ahead = [slice(None)] * 3
        behind = [slice(None)] * 3
        ahead[axis], behind[axis] = slice(1, None), slice(None, -1)
        one, two = inside[tuple(behind)], inside[tuple(ahead)]
        for start_inside in (True, False):
            spots = np.argwhere((one & ~two) if start_inside else (~one & two))
            corner_at = spots.copy()
            if not start_inside:
                corner_at[:, axis] += 1  # the inside end of the crossed edge
            ring = []
            for du, dv in ((0, 0), (-1, 0), (-1, -1), (0, -1)):
                at = spots.copy()
                at[:, u] += du
                at[:, v] += dv
                local = corner_at - at
                row = row_of[np.ravel_multi_index(at.T, shape)]
                code = local[:, 0] * 4 + local[:, 1] * 2 + local[:, 2]
                ring.append(number[row * 8 + _GROUP[kind[row], code]])
            quad = np.column_stack(ring)
            quads.append(quad if start_inside else quad[:, ::-1])
    quads = np.concatenate(quads)
    p = points[quads]
    longer = np.linalg.norm(p[:, 2] - p[:, 0], axis=1) > np.linalg.norm(p[:, 3] - p[:, 1], axis=1)
    quads = np.where(longer[:, None], np.roll(quads, -1, axis=1), quads)
    triangles = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])
    return points, triangles
