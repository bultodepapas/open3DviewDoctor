"""The numbers that decide what a candidate counts as. Nothing here decides anything.

Every function compares a mesh with the label map of its structure (``Evidence``), or with the
pipeline's own surface. Lengths are in millimetres unless a name says otherwise.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, minimum_spanning_tree
from scipy.spatial import cKDTree
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonCore import reference, vtkDoubleArray
from vtkmodules.vtkCommonDataModel import vtkStaticCellLocator
from vtkmodules.vtkFiltersCore import vtkImplicitPolyDataDistance

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh, mesh_stats, signed_volume_mm3
from trasluz.mesh.distance import distance_to_surface, surface_samples, weighted_percentile
from trasluz.mesh.polydata import to_polydata
from trasluz.mesh.voxelise import revoxelise, surface_fraction
from trasluz.verify.roundtrip import surface_deviation

from .classes import class_shares
from .evidence import Evidence

#: Above this many triangles the test for self-intersection is not run (time).
MAX_CROSSING_TRIANGLES = 600_000
#: A piece of the label map or of the mesh smaller than this is not counted as a piece.
SMALL_PIECE_VOXELS = 8
#: Places at which the direction of a surface is compared with its surroundings.
ROUGHNESS_PLACES = 4000
#: Changed places that are compared with their surroundings, the strongest first.
MAX_PLACES = 1500
#: A place counts as changed when the surface moved by more than this.
CHANGED_PX = 0.25
#: A place departs further from the slices than the measured surface does there, if by more than this.
ROOM_PX = 0.1
Numbers = dict[str, float | int | bool | str | None]


def _shells(mesh: TriangleMesh) -> tuple[int, np.ndarray]:
    """Number of connected surfaces, and which one each triangle belongs to."""
    t, n = mesh.triangles, len(mesh.points)
    ends = (np.concatenate([t[:, 0], t[:, 1]]), np.concatenate([t[:, 1], t[:, 2]]))
    graph = coo_matrix((np.ones(len(ends[0]), bool), ends), shape=(n, n))
    _, of_point = connected_components(graph, directed=False)
    names, of_triangle = np.unique(of_point[t[:, 0]], return_inverse=True)
    return len(names), of_triangle


def crossing_triangles(mesh: TriangleMesh) -> int | None:
    """Triangles that pass through another triangle they share no corner with. None: not run."""
    hit = crossings(mesh)
    return None if hit is None else int(hit.sum())


def crossings(mesh: TriangleMesh) -> np.ndarray | None:
    """Which ones they are, one truth value per triangle."""
    t = mesh.triangles
    if len(t) > MAX_CROSSING_TRIANGLES:
        return None
    corners = mesh.points[t]
    centre = corners.mean(axis=1)
    reach = np.linalg.norm(corners - centre[:, None], axis=2).max(axis=1)
    pairs = _near_pairs(centre, reach)
    hit = np.zeros(len(t), dtype=bool)
    low, high = corners.min(axis=1), corners.max(axis=1)
    for start in range(0, len(pairs), 1_000_000):
        a, b = pairs[start : start + 1_000_000].T
        boxes = np.all((low[a] <= high[b]) & (low[b] <= high[a]), axis=1)
        a, b = a[boxes], b[boxes]
        apart = ~(t[a][:, :, None] == t[b][:, None, :]).any(axis=(1, 2))
        a, b = a[apart], b[apart]
        cross = _edges_cut(corners[a], corners[b]) | _edges_cut(corners[b], corners[a])
        hit[a[cross]] = hit[b[cross]] = True
    return hit


def _near_pairs(centre: np.ndarray, reach: np.ndarray) -> np.ndarray:
    """Pairs of triangles whose enclosing balls meet. Triangles are grouped by size, so that a few
    large ones do not make every small one look far."""
    size = np.ceil(np.log2(np.maximum(reach, 1e-9))).astype(int)
    groups = [np.flatnonzero(size == s) for s in np.unique(size)]
    trees = [cKDTree(centre[g]) for g in groups]
    found = []
    for n, (g, tree) in enumerate(zip(groups, trees, strict=True)):
        found.append(g[tree.query_pairs(2 * reach[g].max(), output_type="ndarray")])
        for m in range(n):  # smaller ones near each of these
            near = trees[m].query_ball_point(centre[g], reach[g] + reach[groups[m]].max())
            count = [len(x) for x in near]
            if sum(count):
                other = groups[m][np.concatenate([np.asarray(x, dtype=np.int64) for x in near])]
                found.append(np.column_stack([np.repeat(g, count), other]))
    pairs = np.concatenate(found)
    gap = np.linalg.norm(centre[pairs[:, 0]] - centre[pairs[:, 1]], axis=1)
    return pairs[gap <= reach[pairs].sum(axis=1)]


def _edges_cut(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    """Per pair: whether an edge of the first triangle passes through the second one."""
    v0 = second[:, 0]
    e1, e2 = second[:, 1] - v0, second[:, 2] - v0
    normal = np.cross(e1, e2)
    out = np.zeros(len(first), dtype=bool)
    for n in range(3):
        p, d = first[:, n], first[:, (n + 1) % 3] - first[:, n]
        along = np.einsum("ij,ij->i", normal, d)
        ok = np.abs(along) > 1e-14
        safe = np.where(ok, along, 1.0)
        s = np.einsum("ij,ij->i", normal, v0 - p) / safe
        spot = p + s[:, None] * d - v0
        size = np.einsum("ij,ij->i", normal, normal)
        size = np.where(size > 0, size, 1.0)
        u = np.einsum("ij,ij->i", np.cross(spot, e2), normal) / size
        v = np.einsum("ij,ij->i", np.cross(e1, spot), normal) / size
        out |= ok & (s > 0) & (s < 1) & (u > 0) & (v > 0) & (u + v < 1)
    return out


# -- a surface against the label map ------------------------------------------


def surface_numbers(
    mesh: TriangleMesh,
    evidence: Evidence,
    measured: TriangleMesh | None = None,
    model_resolution_mm: float | None = None,
) -> Numbers:
    """Everything ``rules.py`` needs to know about a whole surface of one structure."""
    e = evidence
    px, gap = e.pixel_mm, e.interval_mm
    stats = mesh_stats(mesh)
    out: Numbers = {
        "pixel_mm": px,
        "interval_mm": gap,
        "triangles": stats.n_triangles,
        "watertight": stats.watertight,
        "faces_outward": stats.signed_volume_mm3 > 0,
        "crossing_triangles": crossing_triangles(mesh),
        "thin": bool(surface_fraction(e.mask.data) >= 0.5),
    }
    if not stats.watertight or stats.signed_volume_mm3 <= 0:
        return out  # volumes and voxel counts mean nothing for an open or inverted surface

    held = e.filled_voxels(mesh)
    out |= _overlap(held, e, mesh)
    deviation = surface_deviation(mesh, e.mask, model_resolution_mm)
    out |= {
        "volume_change_pct": 100 * (stats.signed_volume_mm3 / e.volume_mm3 - 1),
        "voxel_change_pct": 100 * (float(held.sum()) / float(e.mask.data.sum()) - 1),
        "label_p95_voxels": deviation.p95_voxels,
        "label_max_voxels": deviation.max_voxels,
        "label_max_mm": deviation.max_mm,
    }

    k, length, d, middle = e.sections(mesh)
    if len(k):
        out |= {
            "outline_mean_mm": float(np.average(d, weights=length + 1e-12)),
            "outline_p95_px": weighted_percentile(np.abs(d), length + 1e-12, 95) / px,
            "outline_max_px": float(np.abs(d).max()) / px,
        }
    points, area = surface_samples(mesh, max(2 * px, gap / 2))
    added, removed = e.distance_to_evidence(points)
    out |= {
        "added_max_mm": float(added.max()),
        "removed_max_mm": float(removed.max()),
        "added_max_px": float(added.max()) / px,
        "removed_max_px": float(removed.max()) / px,
        "unsupported_area_pct": 100 * float(area[np.maximum(added, removed) > px].sum() / area.sum()),
        "worst_slice": _slice_of(e, points[int(np.argmax(np.maximum(added, removed)))]),
    }
    out |= class_shares(points, area, e)
    # Voxels of the slices that the mesh no longer holds, by how deep they lie: sees what a sample
    # of the surface cannot, such as a missing piece.
    depth = np.minimum(e.outline[e.mask.data & ~held], 1e3)
    out["voxel_depth_max_px"] = float(depth.max()) / px if len(depth) else 0.0
    if added.max() > px:  # a gap between measured pieces may be crossed, by an estimate only
        ways = corridors(e)
        excess = [np.maximum(_to_segment(points, w.start, w.stop) - w.radius, 0) for w in ways]
        stray = np.minimum(added, np.min(excess, axis=0)) if ways else added
        out["added_beyond_gaps_px"] = float(stray.max()) / px
    else:
        out["added_beyond_gaps_px"] = out["added_max_px"]
    out |= _pieces(held, e, mesh)
    out |= {
        "shift_in_slice_px": _shift_in_slice_mm(e, k, length, d, middle) / px,
        "shift_across_mm": _shift_across_mm(mesh, e, measured),
        "roughness_deg": roughness_deg(mesh, e),
    }
    if measured is not None:
        out |= change_numbers(mesh, measured, e)
        change = signed_change(points, measured)
        alone, place = change_alone_mm(points, change, e)
        height = e.mask.patient_to_index(points[place][None])[0, 2]
        out |= {
            **_departures("added", points, added, measured, e),
            **_departures("removed", points, removed, measured, e),
            **_ends(points, added, removed, change, e),
            "outline_new_px": _new(middle, np.abs(d), measured) / px,
            "change_alone_px": alone / px,
            "change_alone_slice": _slice_of(e, points[place]),
            "change_alone_between": bool(abs(height - np.rint(height)) > 0.25),
            "changed_area_pct": 100 * float(area[np.abs(change) > CHANGED_PX * px].sum() / area.sum()),
        }
    return out


def _new(points: np.ndarray, excess: np.ndarray, measured: TriangleMesh) -> float:
    """The largest departure from the slices, in mm, that the measured surface did not have there.

    A lump is a departure and a change at the same place. Where the pipeline's own surface already
    lay off the outline, only what was moved counts.
    """
    top, order = 0.0, np.argsort(excess)[::-1]
    for start in range(0, len(order), 4000):
        some = order[start : start + 4000]
        if excess[some[0]] <= top:
            break
        moved = distance_to_surface(points[some], measured)
        top = max(top, float(np.minimum(excess[some], moved).max()))
    return top


def more_than_measured(
    points: np.ndarray, excess: np.ndarray, measured: TriangleMesh, e: Evidence, side: int
) -> np.ndarray:
    """By how much each point departs further from the slices than the measured surface next to it,
    in mm. ``side``: 0 for added, 1 for removed. Never more than ``excess``, nor than the way the
    surface moved: the evidence jumps from slice to slice, so the difference alone could be."""
    near = nearest_on(points, measured)
    more = np.maximum(excess - e.distance_to_evidence(near)[side], 0.0)
    return np.minimum(more, np.linalg.norm(points - near, axis=1))


def nearest_on(points: np.ndarray, mesh: TriangleMesh) -> np.ndarray:
    """The closest point of a surface to each point."""
    find = vtkStaticCellLocator()
    find.SetDataSet(to_polydata(mesh))
    find.BuildLocator()
    out, at = np.empty_like(points), [0.0, 0.0, 0.0]
    cell, sub, far = reference(0), reference(0), reference(0.0)
    for n, p in enumerate(points):
        find.FindClosestPoint(p, at, cell, sub, far)
        out[n] = at
    return out


def _departures(name: str, points, excess, measured: TriangleMesh, e: Evidence) -> Numbers:
    """How far the surface departs from the slices where the measured surface does not already.

    ``_new`` is the largest increase at one place. ``_changed`` is the largest departure, in full,
    among the places that depart further than before by more than ``ROOM_PX``.
    """
    px, side = e.pixel_mm, ("added", "removed").index(name)
    new = changed = 0.0
    order = np.argsort(excess)[::-1]
    for start in range(0, len(order), 4000):
        some = order[start : start + 4000]
        if excess[some[0]] <= max(min(new, changed), ROOM_PX * px):
            break
        more = more_than_measured(points[some], excess[some], measured, e, side)
        new = max(new, float(more.max()))
        changed = max(changed, float(excess[some][more > ROOM_PX * px].max(initial=0.0)))
    return {f"{name}_new_px": new / px, f"{name}_changed_px": changed / px}


def signed_change(points: np.ndarray, measured: TriangleMesh) -> np.ndarray:
    """Distance to the measured surface in mm, positive outside it."""
    distance = vtkImplicitPolyDataDistance()
    distance.SetInput(to_polydata(measured))
    out = vtkDoubleArray()
    distance.FunctionValue(numpy_to_vtk(np.ascontiguousarray(points), deep=True), out)
    return vtk_to_numpy(out).copy()


def change_alone_mm(points: np.ndarray, change: np.ndarray, e: Evidence) -> tuple[float, int]:
    """The largest change at one place that its surroundings do not share, and which point it is.

    Between two slices the outline is free, so no slice contradicts a lump there. But another way
    of filling a gap changes long stretches of a surface alike, and a lump changes one spot. Each
    changed point is compared with the surface at the same height above the slice, 4 to 8 pixels
    away: what counts is by how much it exceeds the third quarter of those changes.
    """
    px, gap = e.pixel_mm, e.mask.spacing[2]
    index = e.mask.patient_to_index(points)
    flat, height = index[:, :2] * e.mask.spacing[:2], index[:, 2]
    strong = np.flatnonzero(np.abs(change) > 0.4 * px)
    if not len(strong):
        place = int(np.abs(change).argmax())
        return float(abs(change[place])), place
    # One point per pixel, the strongest first.
    strong = strong[np.argsort(-np.abs(change[strong]))]
    cell = np.column_stack([flat[strong] / px, height[strong] * gap / px]).round().astype(np.int64)
    strong = strong[np.sort(np.unique(cell, axis=0, return_index=True)[1])][:MAX_PLACES]
    tree, top, place = cKDTree(flat), 0.0, int(strong[0])
    for at, near in zip(strong, tree.query_ball_point(flat[strong], 8 * px), strict=True):
        size = abs(change[at])
        if size <= top:
            break
        near = np.asarray(near)
        away = np.linalg.norm(flat[near] - flat[at], axis=1)
        around = near[(away >= 4 * px) & (np.abs(height[near] - height[at]) <= 0.1)]
        shared = 0.0
        if len(around) >= 8:
            shared = max(float(np.quantile(change[around] * np.sign(change[at]), 0.75)), 0.0)
        if size - shared > top:
            top, place = size - shared, int(at)
    return top, place


def _slice_of(e: Evidence, point: np.ndarray) -> int:
    """Number of the scan's slice nearest to a point, from 1."""
    z = e.mask.patient_to_index(point[None])[0, 2] - e.scan_ends[0]
    return int(np.clip(np.rint(z), 0, e.scan_ends[1] - e.scan_ends[0])) + 1


def _overlap(held: np.ndarray, e: Evidence, mesh: TriangleMesh) -> Numbers:
    """Does the mesh lie on its own structure, on another one, or on its mirror image?"""
    count = max(int(held.sum()), 1)
    own = float((held & e.mask.data).sum()) / count
    under = e.others[held]
    other = float(np.bincount(under[under > 0]).max()) / count if (under > 0).any() else 0.0
    centre = e.centre_mm()
    flipped = mesh.points.copy()
    flipped[:, 0] = 2 * centre[0] - flipped[:, 0]
    mirrored = e.filled_voxels(TriangleMesh(flipped, mesh.triangles[:, ::-1]))

    def agreement(a: np.ndarray) -> float:
        return float((a & e.mask.data).sum() / max((a | e.mask.data).sum(), 1))

    return {
        "own_share": own,
        "other_share": other,
        "agreement": agreement(held),
        "agreement_mirrored": agreement(mirrored),
    }


def _pieces(held: np.ndarray, e: Evidence, mesh: TriangleMesh) -> Numbers:
    names, count = e.pieces
    size = np.bincount(names.ravel(), minlength=count + 1)[1:]
    kept = np.bincount(names[held], minlength=count + 1)[1:]
    real = size >= SMALL_PIECE_VOXELS
    lost = int((real & (kept < 0.5 * size)).sum())
    shells, of = _shells(mesh)
    added = 0
    if shells > 1:
        near = SMALL_PIECE_VOXELS * e.mask.voxel_volume_mm3
        for n in range(shells):
            used, triangles = np.unique(mesh.triangles[of == n], return_inverse=True)
            part = TriangleMesh(mesh.points[used], triangles.reshape(-1, 3))
            holds = revoxelised_share(part, e)
            if signed_volume_mm3(part) > 0 and holds == 0 and (
                signed_volume_mm3(part) > near
                or e.distance_to_evidence(part.points)[0].max() > e.pixel_mm
            ):
                added += 1
    return {"pieces": int(real.sum()), "shells": shells, "pieces_lost": lost, "pieces_added": added}


def revoxelised_share(mesh: TriangleMesh, e: Evidence) -> int:
    return int((e.filled_voxels(mesh) & e.mask.data).sum())


def solid_centre(mesh: TriangleMesh) -> np.ndarray:
    """Centre of the enclosed volume."""
    base = mesh.points.mean(axis=0)
    a, b, c = ((mesh.points - base)[mesh.triangles[:, n]] for n in range(3))
    volume = np.einsum("ij,ij->i", a, np.cross(b, c))
    return base + (volume[:, None] * (a + b + c)).sum(axis=0) / (4 * volume.sum())


def _shift_in_slice_mm(e: Evidence, k, length, d, middle) -> float:
    """The one sideways movement that best explains where the outlines on the slices lie.

    The centre of the whole body would not do: another way of filling the gaps moves it, although
    every outline stays in place.
    """
    index = e.mask.patient_to_index(middle)
    step = 0.5 * e.pixel_mm / np.array(e.mask.spacing[:2])
    slope = np.empty((len(index), 2))
    for axis in range(2):
        away = np.zeros(3)
        away[axis] = step[axis]
        slope[:, axis] = e.on_slice(index + away, k) - e.on_slice(index - away, k)
    slope /= e.pixel_mm
    good = (np.abs(d) < 4 * e.pixel_mm) & (np.linalg.norm(slope, axis=1) > 0.5)
    if good.sum() < 8:
        return float(np.average(np.abs(d), weights=length + 1e-12)) if len(d) else np.inf
    weight = np.sqrt(length[good])[:, None]
    # Distances grow inwards: moving by m changes the distance by slope . m. A constant takes up
    # an even growth or shrinkage.
    rows = np.column_stack([slope[good], np.ones(good.sum())]) * weight
    move, *_ = np.linalg.lstsq(rows, d[good] * weight[:, 0], rcond=None)
    return float(np.linalg.norm(move[:2]))


def _shift_across_mm(mesh: TriangleMesh, e: Evidence, measured: TriangleMesh | None) -> float:
    """How far the centre of the body moved from slice to slice."""
    start = e.centre_mm() if measured is None else solid_centre(measured)
    normal = np.cross(e.mask.affine[:3, 0], e.mask.affine[:3, 1])
    normal /= np.linalg.norm(normal)
    return abs(float((solid_centre(mesh) - start) @ normal))


def past_the_ends(points: np.ndarray, e: Evidence) -> np.ndarray:
    """Which points lie before the first or after the last slice that shows the structure."""
    height = e.mask.patient_to_index(points)[:, 2]
    return (height < e.slices[0]) | (height > e.slices[-1])


def _ends(points, added, removed, change, e: Evidence) -> Numbers:
    """The numbers with a limit, only past the ends. No hidden slice can test what is there."""
    end = past_the_ends(points, e)
    if not end.any():
        return {"ends_added_px": 0.0, "ends_removed_px": 0.0, "ends_alone_px": 0.0}
    alone, _ = change_alone_mm(points, np.where(end, change, 0.0), e)
    return {
        "ends_added_px": float(added[end].max()) / e.pixel_mm,
        "ends_removed_px": float(removed[end].max()) / e.pixel_mm,
        "ends_alone_px": alone / e.pixel_mm,
    }


def change_numbers(mesh: TriangleMesh, measured: TriangleMesh, e: Evidence) -> Numbers:
    """How far the candidate departs from the pipeline's surface, both ways."""
    if np.array_equal(mesh.points, measured.points) and np.array_equal(
        mesh.triangles, measured.triangles
    ):
        return {"change_mean_mm": 0.0, "change_p95_mm": 0.0, "change_max_mm": 0.0}
    rows = []
    for source, other in ((mesh, measured), (measured, mesh)):
        points, area = surface_samples(source, max(2 * e.pixel_mm, e.interval_mm / 2))
        d = distance_to_surface(points, other)
        rows.append((np.average(d, weights=area), weighted_percentile(d, area, 95), d.max()))
    a, b = np.array(rows)
    names = ("change_mean_mm", "change_p95_mm", "change_max_mm")
    return {n: float(max(x, y)) for n, x, y in zip(names, a, b, strict=True)}


def roughness_deg(mesh: TriangleMesh, e: Evidence) -> float:
    """How much the surface changes direction within half a slice interval, in degrees.

    At places spread evenly over the area: the angle between the surface there and the mean of the
    surface around it, averaged. Terraces from slice to slice raise it, and so does a true fine
    relief, so it only compares two surfaces of one structure. The surface is read at evenly spread
    points and not at its triangles, so that cutting it finer or coarser does not count as a change.
    """
    normal = mesh.area_vectors()
    area = np.linalg.norm(normal, axis=1)
    normal = normal / np.maximum(area, 1e-12)[:, None]
    reach = max(0.5 * e.interval_mm, 2 * e.pixel_mm)
    count = int(np.clip(area.sum() / (reach / 4) ** 2, ROUGHNESS_PLACES, 50 * ROUGHNESS_PLACES))
    order = np.arange(count)
    of = np.searchsorted(np.cumsum(area), (order + 0.5) / count * area.sum()).clip(0, len(area) - 1)
    u, v = (order * 0.7548776662466927) % 1, (order * 0.5698402909980532) % 1  # evenly spread pairs
    u, v = np.where(u + v > 1, 1 - u, u), np.where(u + v > 1, 1 - v, v)
    corner = mesh.points[mesh.triangles[of]]
    points = np.einsum("nc,ncx->nx", np.column_stack([1 - u - v, u, v]), corner)
    normal, angles = normal[of], []
    places = order[:: max(count // ROUGHNESS_PLACES, 1)]
    for i, near in zip(places, cKDTree(points).query_ball_point(points[places], reach), strict=True):
        around = normal[near]
        mean = around[around @ normal[i] > -0.1].sum(axis=0)  # not the far side of a thin part
        cos = mean @ normal[i] / max(float(np.linalg.norm(mean)), 1e-12)
        angles.append(np.degrees(np.arccos(np.clip(cos, -1, 1))))
    return float(np.mean(angles))


# -- parts that are not the whole structure ------------------------------------


class Corridor(NamedTuple):
    """A gap between two measured pieces."""

    start: np.ndarray
    stop: np.ndarray
    radius: float
    pieces: tuple[int, int]
    """Which two pieces, numbered from the largest, 1."""
    voxels: tuple[int, int]
    """Their sizes."""
    empty_slices: int
    """Slices of the scan between the two ends that show neither of them."""


def corridors(e: Evidence) -> list[Corridor]:
    """The shortest gaps that would join the measured pieces.

    The ends are the two voxels of the pieces that lie closest together. The radius is that of the
    thicker piece near its end: the largest depth within a slice, within two radii of the end.
    """
    names, count = e.pieces
    size = np.bincount(names.ravel(), minlength=count + 1)
    real = [n for n in range(1, count + 1) if size[n] >= SMALL_PIECE_VOXELS]
    if len(real) < 2:
        return []
    points = [e.mask.index_to_patient(np.argwhere(names == n)) for n in real]
    trees = [cKDTree(p) for p in points]
    gap = np.zeros((len(real), len(real)))
    ends = {}
    for a in range(len(real)):
        for b in range(a + 1, len(real)):
            d, i = trees[a].query(points[b])
            j = int(d.argmin())
            gap[a, b] = d[j]
            ends[a, b] = (points[a][i[j]], points[b][j])
    out = []
    rank = {n: 1 + sum(size[m] > size[n] or (size[m] == size[n] and m < n) for m in real) for n in real}
    voxels = np.argwhere(e.mask.data)
    placed = e.mask.index_to_patient(voxels)
    for a, b in zip(*minimum_spanning_tree(gap).nonzero(), strict=True):
        start, stop = ends[int(a), int(b)]
        radius = e.pixel_mm
        for end in (start, stop):
            near = np.linalg.norm(placed - end, axis=1) <= 2 * e.interval_mm
            depth = e.outline[tuple(voxels[near].T)] + min(e.mask.spacing[:2]) / 2
            radius = max(radius, float(np.minimum(depth, 1e3).max()))
        at = np.rint(e.mask.patient_to_index(np.stack([start, stop]))[:, 2]).astype(int)
        a, b = real[int(a)], real[int(b)]
        found = Corridor(
            start, stop, radius, (rank[a], rank[b]), (int(size[a]), int(size[b])),
            max(int(abs(at[1] - at[0])) - 1, 0),
        )  # fmt: skip
        out.append(found)
    return out


def _to_segment(points: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    d = b - a
    t = np.clip((points - a) @ d / max(float(d @ d), 1e-12), 0, 1)
    return np.linalg.norm(points - a - t[:, None] * d, axis=1)


def bridge_numbers(mesh: TriangleMesh, e: Evidence) -> Numbers:
    """A part that joins measured pieces: does it stay in the gap, and how long is the gap?"""
    stats = mesh_stats(mesh)
    out: Numbers = {
        "pixel_mm": e.pixel_mm,
        "interval_mm": e.interval_mm,
        "watertight": stats.watertight,
        "faces_outward": stats.signed_volume_mm3 > 0,
        "gaps": 0,
    }
    ways = corridors(e)
    out["gaps"] = len(ways)
    points, _ = surface_samples(mesh, max(2 * e.pixel_mm, e.interval_mm / 2))
    if not ways or not len(points):
        return out
    excess = np.stack([_to_segment(points, w.start, w.stop) - w.radius for w in ways])
    way = int(excess.max(axis=1).argmin())
    chosen = ways[way]
    supported, _ = e.distance_to_evidence(points)
    # A bridge may reach into the measured pieces it joins; only what lies outside them counts.
    stray = np.minimum(np.maximum(excess[way], 0), supported)
    touches = [float(np.linalg.norm(points - end, axis=1).min()) for end in chosen[:2]]
    return out | {
        "gap_mm": float(np.linalg.norm(chosen.stop - chosen.start)),
        "gap_radius_mm": chosen.radius,
        "gap_empty_slices": chosen.empty_slices,
        "joins": "{}-{}".format(*sorted(chosen.pieces)),
        "smaller_piece_voxels": min(chosen.voxels),
        "stray_max_px": float(stray.max()) / e.pixel_mm,
        "from_evidence_max_mm": float(supported.max()),
        "reach_mm": max(touches),
    }


def ghost_numbers(mesh: TriangleMesh, e: Evidence) -> Numbers:
    """A part beyond the scan: is it outside, does it only continue the cut face, how far?"""
    points, _ = surface_samples(mesh, max(2 * e.pixel_mm, e.interval_mm / 2))
    index = e.mask.patient_to_index(points)
    first, last = e.scan_ends
    low = index[:, 2].mean() < (first + last) / 2
    edge, face = (first, first - 0.5) if low else (last, last + 0.5)
    beyond = (face - index[:, 2] if low else index[:, 2] - face) * e.mask.spacing[2]
    cut = 0 <= edge < e.mask.shape[2] and bool(e.mask.data[:, :, edge].any())
    out: Numbers = {
        "pixel_mm": e.pixel_mm,
        "cut_by_scan": cut,
        "inside_scan_mm": float(max(-beyond.min(), 0.0)),
        "length_mm": float(max(beyond.max(), 0.0)),
    }
    if cut:
        d = e.on_slice(index, np.full(len(index), edge))
        out["outside_face_px"] = float(max(-d.min(), 0.0)) / e.pixel_mm
    return out


def completion_numbers(mesh: TriangleMesh, e: Evidence) -> Numbers:
    """As ``ghost_numbers``, and how well the part meets the cut face it goes on from."""
    out = ghost_numbers(mesh, e)
    if out["cut_by_scan"]:
        there, k = face_of(mesh, e)
        differs = there != e.mask.data[:, :, k]
        off = np.abs(e.outline[:, :, k][differs])
        out["face_off_px"] = (float(off.max()) if len(off) else 0.0) / e.pixel_mm
        # Only where the part begins: further out it may be wider than the cut.
        out.pop("outside_face_px", None)
    return out


def face_of(mesh: TriangleMesh, e: Evidence) -> tuple[np.ndarray, int]:
    """The pixels that a part beyond the scan holds where it begins, and the end slice it meets."""
    first, last = e.scan_ends
    low = e.mask.patient_to_index(mesh.points)[:, 2].mean() < (first + last) / 2
    k, way = (first, -1) if low else (last, 1)
    # Just past the outer face of the end slice, where the part begins.
    height = k + way * (0.5 + 0.25 * e.pixel_mm / e.mask.spacing[2])
    affine = e.mask.affine.copy()
    affine[:3, 3] = e.mask.index_to_patient([0, 0, height])
    grid = Volume(np.zeros((*e.mask.shape[:2], 1), bool), affine)
    return revoxelise(mesh, grid)[:, :, 0], k


# -- the image, as a second witness --------------------------------------------


def edge_agreement(
    mesh: TriangleMesh, image: Volume, reach_mm: float, n_points: int = 4000
) -> float | None:
    """Mean strength of the image's edge at the surface, as a share of the strongest edge nearby.

    For points drawn by area, the image is sampled along the normal within ``reach_mm`` and the
    step at the surface is compared with the largest step on that line. 1: the surface sits on
    the edge everywhere. A structure without contrast to its surroundings has no edge to find,
    so this number can only be compared between two surfaces of the same structure.
    """
    from scipy.ndimage import map_coordinates

    area = np.linalg.norm(mesh.area_vectors(), axis=1)
    if not area.sum() > 0:
        return None
    pick = np.random.default_rng(0).choice(len(area), n_points, p=area / area.sum())
    normal = mesh.area_vectors()[pick]
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    centre = mesh.points[mesh.triangles[pick]].mean(axis=1)
    steps = np.linspace(-1.5, 1.5, 13) * reach_mm
    line = centre[:, None] + steps[None, :, None] * normal[:, None]
    index = image.patient_to_index(line.reshape(-1, 3))
    values = map_coordinates(image.data.astype(np.float32), index.T, order=1, mode="nearest")
    values = values.reshape(n_points, len(steps))
    slope = np.abs(values[:, 4:] - values[:, :-4])  # over one reach, centred
    here, most = slope[:, slope.shape[1] // 2], slope.max(axis=1)
    ok = most > 1e-6
    return float((here[ok] / most[ok]).mean()) if ok.any() else None


def edge_distance_mm(
    mesh: TriangleMesh, image: Volume, slice_axis: int, reach_mm: float = 3.0
) -> float | None:
    """Mean distance from the surface to the nearest clear edge of the image, over every slice that
    cuts it: the ``edge_mean_mm`` of a look (``eyes.py``), of all slices together. Each place along the
    outlines counts the same. None: no slice has a clear edge within ``reach_mm`` of the surface."""
    from trasluz.simulate.edges import edges_near
    from trasluz.simulate.section import plane_of, rim

    height = image.patient_to_index(mesh.points)[:, slice_axis]
    low = max(int(np.ceil(height.min())), 0)
    high = min(int(np.floor(height.max())), image.shape[slice_axis] - 1)
    found = [np.zeros(0)]
    for number in range(low, high + 1):
        plane = plane_of(image, slice_axis, number)
        line = rim(mesh, plane)
        if len(line.spots):
            edges = edges_near(plane.image, plane.pitch, line, reach_mm)
            found.append(np.abs(edges.offset_mm[edges.found]))
    size = np.concatenate(found)
    return float(size.mean()) if len(size) else None
