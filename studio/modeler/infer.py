# SPDX-License-Identifier: GPL-3.0-or-later
"""Parts of a structure that the outlines do not hold, taken from something that is known.

A *donor* is a whole surface laid over the structure: the fitted reference shape, the structure's own
mirror image, or the next vertebra. What the donor has and the measured surface has not is cut into
separate pieces. One of them is the result: a closed part that begins just inside the measured surface,
stays out of every other structure and stays within the images.

Nothing here is evidence. The host marks such a part as inferred and compares it with the images.

numpy only. Lengths are LPS millimetres.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import meshes, reference

#: A piece counts as missing where the donor lies further than this outside the measured surface:
#: 1.5 pixels, the distance up to which the checks still take a surface as an estimate; at least this.
APART_MM = 1.5
#: How far a part reaches into the measured surface, so that the two are joined, and how far it stays
#: from other structures.
JOIN_MM, CLEAR_MM = 0.7, 0.3
#: Pieces smaller than this are not offered.
SMALL_MM3 = 60.0
#: Share of the points, the closest ones, that decide how well a donor lies on the structure. The rest
#: may belong to what is missing.
TRUSTED = 0.75
#: Pieces that are looked at, the largest first.
MOST = 12


@dataclass
class Room:
    """Where a part may lie: distance to the nearest other structure, on the slices of the scan."""

    free: np.ndarray
    """mm, positive outside every other structure, at most 10; the grid is wider than the mask's."""
    affine: np.ndarray
    ends: np.ndarray
    """Three rows (lowest, highest index): the images."""

    def index(self, points):
        back = np.linalg.inv(self.affine)
        return points @ back[:3, :3].T + back[:3, 3]

    def left(self, points):
        """mm to the nearest wall of the room, negative behind it."""
        index = self.index(points)
        spacing = np.linalg.norm(self.affine[:3, :3], axis=0)
        inside = np.minimum(index - self.ends[:, 0], self.ends[:, 1] - index) * spacing
        return np.minimum(reference._trilinear(self.free, index) - CLEAR_MM, inside.min(axis=1) - 0.1)


# -- laying a donor over the structure ---------------------------------------------------


def _some(points, count, seed=0):
    if len(points) <= count:
        return np.arange(len(points))
    return np.sort(np.random.default_rng(seed).permutation(len(points))[:count])


def _apart(points, goal, normal):
    """Distance of each point to the surface that the goal's points and normals stand for."""
    near = reference._nearest(points, goal)
    way = points - goal[near]
    far = np.linalg.norm(way, axis=1)
    flat = np.abs(np.einsum("ij,ij->i", way, normal[near]))
    return near, far, np.where(far < 4, flat, far)


def _similarity(a, b, scale=True):
    ca, cb = a.mean(axis=0), b.mean(axis=0)
    u, s, v = np.linalg.svd((a - ca).T @ (b - cb))
    d = np.diag([1, 1, np.sign(np.linalg.det(u @ v))])
    turn = (u @ d @ v).T
    size = (s * np.diag(d)).sum() / ((a - ca) ** 2).sum() if scale else 1.0
    size = float(np.clip(size, 0.8, 1.25))
    return turn, size, cb - size * turn @ ca


def _mirror(a, b):
    """The plane (normal, distance from the origin) whose mirror takes ``a`` closest to ``b``."""
    ca, cb = a.mean(axis=0), b.mean(axis=0)
    cross = (a - ca).T @ (b - cb)
    _, ways = np.linalg.eigh(cross + cross.T)
    normal = ways[:, 0]
    return normal, float(normal @ (ca + cb) / 2)


def _reflected(points, plane):
    normal, away = plane
    return points - 2 * (points @ normal - away)[:, None] * normal


def _closest(d):
    return d <= np.quantile(d, TRUSTED)


def _residual(d):
    return float(d[_closest(d)].mean())


def _settled(plane, some, goal, out, rounds):
    """The plane after some rounds of matching the mirror image with the surface, and how far it is."""
    for _ in range(rounds):
        near, far, _d = _apart(_reflected(some, plane), goal, out)
        ok = _closest(far)
        plane = _mirror(some[ok], goal[near[ok]])
    return plane, _residual(_apart(_reflected(some, plane), goal, out)[2])


def mirrored(points, triangles):
    """The surface in the mirror of its own mid-plane: (points, triangles, facts).

    The plane starts between left and right and may turn by about 25 degrees.
    """
    normal, _ = meshes.normals(points, triangles)
    goal = _some(points, 6000, 1)
    goal, out = points[goal], normal[goal]
    some = points[_some(points, 1500)]
    middle = (points.min(axis=0) + points.max(axis=0)) / 2
    best = None
    # What is missing on one side pulls the middle to the other, so the plane also starts beside it.
    starts = [(0, 0, 0), (12, 0, 0), (-12, 0, 0), (0, 12, 0), (0, -12, 0)]
    starts += [(0, 0, aside) for aside in (-8, -4, 4, 8)]
    for tilt, turn, aside in starts:
        a, b = np.radians([tilt, turn])
        way = np.array([np.cos(a) * np.cos(b), np.sin(b), np.sin(a)])
        way /= np.linalg.norm(way)
        plane = way, float(way @ (0.5 * middle + 0.5 * points.mean(axis=0))) + aside
        plane, residual = _settled(plane, some[::4], goal[::4], out[::4], 15)
        if best is None or residual < best[0]:
            best = residual, plane
    plane, residual = _settled(best[1], some, goal, out, 30)
    lean = float(np.degrees(np.arccos(np.clip(abs(plane[0][0]), 0, 1))))
    facts = {"residual_mm": residual, "plane_lean_deg": lean, "plane": plane}
    return _reflected(points, plane), triangles[:, ::-1], facts


def _carried(state, some, goal, rounds, scale_from):
    turn, size, shift = state
    for n in range(rounds):
        there = size * some @ turn.T + shift
        # From what this structure shows to the other: what it lacks must not pull.
        near = reference._nearest(goal, there)
        far = np.linalg.norm(goal - there[near], axis=1)
        ok = _closest(far)
        turn, size, shift = _similarity(some[near[ok]], goal[ok], scale=n >= scale_from)
    return (turn, size, shift), float(far[ok].mean())


def brought_over(points, triangles, goal_points):
    """Another structure's surface turned, moved and scaled onto this one: (points, facts)."""
    own = goal_points[_some(goal_points, 1500, 2)]
    some = points[_some(points, 6000)]
    middle, best = points.mean(axis=0), None
    for tilt, aside in ((-30, 0), (-15, 0), (0, 0), (15, 0), (30, 0), (0, -6), (0, 6)):
        turn = reference._rotation(np.array([np.radians(tilt), 0, 0]))
        start = turn, 1.0, goal_points.mean(axis=0) + [aside, 0, 0] - turn @ middle
        state, far = _carried(start, some[::4], own[::4], 15, 8)
        if best is None or far < best[0]:
            best = far, state
    (turn, size, shift), _ = _carried(best[1], some, own, 30, 0)
    there = size * points @ turn.T + shift
    way, _ = meshes.normals(there, triangles)
    pick = _some(there, 6000, 1)
    _, _, d = _apart(goal_points[_some(goal_points, 6000, 1)], there[pick], way[pick])
    return there, {"residual_mm": _residual(d), "scale": size}


# -- what the donor has more --------------------------------------------------------------


def _named(mask):
    """Connected groups of cells (faces connect), numbered from 1, the largest first."""
    at = np.argwhere(mask)
    number = np.full(mask.shape, -1)
    number[tuple(at.T)] = np.arange(len(at))
    name = np.arange(len(at))
    pairs = []
    for axis in range(3):
        step = np.zeros(3, dtype=int)
        step[axis] = 1
        other = at + step
        ok = other[:, axis] < mask.shape[axis]
        m = number[tuple(other[ok].T)]
        pairs.append(np.column_stack([np.flatnonzero(ok), m])[m >= 0])
    a, b = np.concatenate(pairs).T if pairs else (np.zeros(0, int), np.zeros(0, int))
    while len(at):
        low = name.copy()
        np.minimum.at(low, a, name[b])
        np.minimum.at(low, b, name[a])
        low = low[low]
        if np.array_equal(low, name):
            break
        name = low
    _, of, size = np.unique(name, return_inverse=True, return_counts=True)
    rank = np.argsort(np.argsort(-size, kind="stable"), kind="stable")
    out = np.zeros(mask.shape, dtype=int)
    out[tuple(at.T)] = rank[of] + 1 if len(at) else 0
    return out


def _near_ball(mask, radius):
    """Cells within ``radius`` cells of a mask."""
    reach = int(np.floor(radius))
    out = np.pad(mask, reach)
    found = out.copy()
    steps = range(-reach, reach + 1)
    for i in steps:
        for j in steps:
            for k in steps:
                if 0 < i * i + j * j + k * k <= radius * radius:
                    found |= np.roll(out, (i, j, k), (0, 1, 2))
    return found[(slice(reach, -reach or None),) * 3]


def _signed(places, inside, points, triangles):
    """Distance in mm to a surface, positive inside, at most BAND. Asks only the corners nearby."""
    out = np.where(inside, reference.BAND, -reference.BAND)
    low, high = places.min(axis=0) - reference.BAND, places.max(axis=0) + reference.BAND
    corner = ((points > low) & (points < high)).all(axis=1)
    kept = triangles[corner[triangles].all(axis=1)]
    if not len(kept):
        return out
    d = np.minimum(reference.distance_to(places, *meshes.compact(points, kept)), reference.BAND)
    return np.where(inside, d, -d)


def missing(piece, donor, triangles, *, reach_mm, step=1.0):
    """What the donor has outside the measured surface, piece by piece, the largest first:
    (volume in mm3, points, triangles)."""
    own, faces = piece.measured_points, piece.measured_triangles
    low = np.maximum(donor.min(axis=0), own.min(axis=0) - reach_mm) - 4
    high = np.minimum(donor.max(axis=0), own.max(axis=0) + reach_mm) + 4
    shape = tuple(np.ceil((high - low) / step).astype(int) + 1)
    have = reference._inside((donor - low) / step, triangles, shape)
    known = reference._inside((own - low) / step, faces, shape)

    # The heart of each piece: well outside the measured surface and not a thin sheet.
    apart = max(APART_MM, 1.5 * piece.pixel_mm) / step
    heart = have & ~_near_ball(known, apart) & ~_near_ball(~have, 1)
    at = np.argwhere(heart)
    heart[tuple(at.T)] = piece.room.left(low + at * step) > step if len(at) else False
    name = _named(heart)
    grow = (apart + 1) * step + JOIN_MM
    pick = own[_some(own, 20000, 3)]
    pieces = []
    for n in range(1, min(int(name.max()), MOST) + 1):
        seeds = np.argwhere(name == n)
        if len(seeds) * step**3 < 0.15 * SMALL_MM3:
            break
        lo, hi = np.maximum(seeds.min(axis=0) - 6, 0), np.minimum(seeds.max(axis=0) + 7, shape)
        cells = np.argwhere(np.ones(hi - lo, dtype=bool)) + lo
        around = grow - step * np.linalg.norm(
            cells - seeds[reference._nearest(cells * 1.0, seeds * 1.0)], axis=1
        )
        some = around > -2 * step
        cells, places = cells[some], low + cells[some] * step
        depth = _signed(places, known[tuple(cells.T)], own, faces)
        values = np.minimum.reduce([
            around[some],
            _signed(places, have[tuple(cells.T)], donor, triangles),
            JOIN_MM - depth,
            piece.room.left(places),
            reach_mm - 0.5 * step - np.linalg.norm(places - pick[reference._nearest(places, pick)], axis=1),
        ])  # fmt: skip
        field = np.full(tuple(hi - lo), -reference.BAND)
        field[tuple((cells - lo).T)] = values
        kept = _named(field > 0) == 1  # one body, the largest
        field = np.where(kept | (field <= 0), field, -1e-3)
        size = float(kept.sum()) * step**3
        # The cells are wider than the joint is deep, so one beside the measured surface will do.
        joined = kept[tuple((cells - lo).T)] & (depth > -step)
        if size >= SMALL_MM3 and joined.any():
            pieces.append((size, field, low + lo * step))
    out = []
    for size, field, corner in sorted(pieces, key=lambda p: -p[0]):
        points, faces = meshes.surface_of(np.pad(field, 1, constant_values=-1.0))
        points = (points - 1) * step + corner
        out.append((size, points, meshes.outward(points, faces)))
    return out


def one_of(pieces, which):
    """``ValueError`` when there is no such piece, with what there is."""
    if not pieces:
        raise ValueError("it has nothing of note that the measured surface does not have")
    if which > len(pieces):
        sizes = ", ".join(f"{p[0]:.0f}" for p in pieces)
        raise ValueError(f"there are only {len(pieces)} missing pieces, of {sizes} mm3")
    return pieces[which - 1]


# -- what the other bases say ---------------------------------------------------------------

#: A part of which at least this share is its own mirror image lies on the mid-plane.
SELF_MIRRORED = 0.25


def cells_of(piece, points, triangles, step=1.0):
    """Middles of the cubic cells of a part, 1 mm wide. Only those well outside the measured surface,
    where there are any: beside it every basis agrees."""
    low = points.min(axis=0) - 4
    shape = tuple(np.ceil((points.max(axis=0) + 4 - low) / step).astype(int) + 1)
    held = reference._inside((points - low) / step, triangles, shape)
    own = reference._inside((piece.measured_points - low) / step, piece.measured_triangles, shape)
    apart = max(APART_MM, 1.5 * piece.pixel_mm) / step
    outside = held & ~own
    far = outside & ~_near_ball(own, apart)
    return low + np.argwhere(far if far.sum() >= 20 else outside) * step


def share_in(cells, points, triangles, step=1.0):
    """Share of the cells that lie inside a closed surface."""
    if not len(cells):
        return 0.0
    low = cells.min(axis=0) - 2 * step
    shape = tuple(np.ceil((cells.max(axis=0) - low) / step).astype(int) + 3)
    held = reference._inside((points - low) / step, triangles, shape)
    return float(held[tuple(np.rint((cells - low) / step).astype(int).T)].mean())


def on_mid_plane(cells, points, triangles, plane):
    return share_in(cells, _reflected(points, plane), triangles[:, ::-1]) >= SELF_MIRRORED
