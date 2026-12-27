"""Gate 5: compare a mesh with the mask it was made from.

How deviation is computed (the only implementation in the project)
------------------------------------------------------------------
Two surfaces are compared: the mesh, and the exact boundary of the mask, which
is the set of voxel faces between inside and outside. The boundary is rebuilt
here from the mask itself, not taken from the meshing stage.

1. Both surfaces are sampled at every triangle corner and at the centre of every
   triangle. A triangle with a side longer than 1.5 times the largest voxel side
   is first divided evenly until its parts are smaller than that.
2. For each sample, the exact distance to the nearest point on the other surface
   is found (vtkImplicitPolyDataDistance), once per unit. ``mm`` is the distance in patient space. ``voxels``
   is the distance in index space, where every voxel is a unit cube: on a
   0.5 x 0.5 x 4.4 mm grid an error of 0.5 mm within the slice counts as one
   voxel, and so does an error of 4.4 mm across slices. The nearest point can
   differ between the two, so on such a grid one is not a multiple of the other.
3. The 95th percentile is weighted by surface area. It is computed in each
   direction (mesh to mask, mask to mesh) and the larger value is reported. The
   maximum is the largest value over both directions.

Volume is checked twice: the volume the mesh encloses, and the voxels whose
centres lie inside the mesh after it is put back on the mask's grid.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkDoubleArray
from vtkmodules.vtkFiltersCore import vtkImplicitPolyDataDistance

from trasluz.core.gates import GateResult, Outcome
from trasluz.core.report import MeshFacts
from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh, mesh_stats, to_polydata


@dataclass(frozen=True)
class RoundTripLimits:
    """Starting values from docs/accuracy-and-verification.md, to be tuned on phantoms.

    ``thin_surface_fraction`` is this module's definition of "thin or small": at
    least this share of the mask's voxels has a face on the outside. A plate four
    voxels thick has a share of one half.
    """

    volume_change_pct: float = 2.0
    volume_change_thin_pct: float = 5.0
    deviation_p95_voxels: float = 1.0
    deviation_max_voxels: float = 2.0
    thin_surface_fraction: float = 0.5


@dataclass(frozen=True)
class Deviation:
    p95_mm: float
    max_mm: float
    p95_voxels: float
    max_voxels: float


@dataclass(frozen=True)
class RoundTripResult:
    facts: MeshFacts
    gates: list[GateResult]
    deviation: Deviation | None
    revoxelised_volume_change_pct: float
    thin_or_small: bool

    @property
    def passed(self) -> bool:
        return not any(g.stops_pipeline for g in self.gates)


# -- the mask's own surface ------------------------------------------------


def mask_surface(mask: Volume) -> TriangleMesh:
    """The voxel faces between inside and outside, in LPS mm. Winding is not meaningful."""
    inside = np.pad(mask.data.astype(bool), 1)
    faces = []
    for axis in range(3):
        lo = np.argwhere(np.diff(inside, axis=axis)).astype(np.float64) - 1.0
        u, v = ((np.eye(3)[(axis + n) % 3] * 0.5) for n in (1, 2))
        centre = lo + np.eye(3)[axis] * 0.5
        faces.append(np.stack([centre - u - v, centre + u - v, centre + u + v, centre - u + v], 1))
    corners = np.concatenate(faces)
    shape = np.array(inside.shape) + 1
    flat = np.ravel_multi_index(np.rint(corners + 1.5).astype(np.int64).reshape(-1, 3).T, shape)
    _, first, inverse = np.unique(flat, return_index=True, return_inverse=True)
    quads = inverse.reshape(-1, 4)
    return TriangleMesh(
        points=mask.index_to_patient(corners.reshape(-1, 3)[first]),
        triangles=np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]),
    )


# -- putting a mesh back on a grid -----------------------------------------


def revoxelise(mesh: TriangleMesh, grid: Volume, chunk: int = 2_000_000) -> np.ndarray:
    """Boolean array on ``grid``: True where the voxel centre lies inside the mesh.

    Counts signed crossings along k. Sample lines are moved by about a millionth
    of a voxel, so that none meets an edge of a grid-aligned mesh.
    """
    p = grid.patient_to_index(mesh.points) - np.array([1.234e-6, 2.718e-6, 0.0])
    ni, nj, nk = grid.shape
    crossings = np.zeros((ni, nj, nk + 1), dtype=np.int32)
    corner = p[mesh.triangles][:, :, :2]
    lo = np.maximum(np.ceil(corner.min(axis=1)), 0).astype(np.int64)
    hi = np.minimum(np.floor(corner.max(axis=1)), [ni - 1, nj - 1]).astype(np.int64)
    size = np.maximum(hi - lo + 1, 0)
    count = size[:, 0] * size[:, 1]
    hit = np.flatnonzero(count)
    batches = np.cumsum(count[hit]) // chunk
    for b in np.unique(batches):
        sel = hit[batches == b]
        tri = np.repeat(sel, count[sel])
        n = np.arange(len(tri)) - np.repeat(np.cumsum(count[sel]) - count[sel], count[sel])
        i = lo[tri, 0] + n // size[tri, 1]
        j = lo[tri, 1] + n % size[tri, 1]
        _add_crossings(crossings, p, mesh.triangles[tri], i, j, nk)
    return np.cumsum(crossings, axis=2)[:, :, :nk] != 0


def _add_crossings(crossings, p, triangles, i, j, nk) -> None:
    """Add +1 or -1 at the first voxel past each place where a k-line meets a triangle."""
    at = np.stack([i, j], axis=1).astype(np.float64)
    weights = []
    for n in range(3):
        a, b = triangles[:, (n + 1) % 3], triangles[:, (n + 2) % 3]
        # Same operand order from both sides of an edge, so rounding cannot open a gap.
        swap = a > b
        first, second = np.where(swap, b, a), np.where(swap, a, b)
        d, e = p[second, :2] - p[first, :2], at - p[first, :2]
        cross = d[:, 0] * e[:, 1] - d[:, 1] * e[:, 0]
        cross = np.where(cross == 0.0, np.finfo(float).tiny, cross)
        weights.append(np.where(swap, -cross, cross))
    w = np.stack(weights, axis=1)
    up, down = np.all(w > 0, axis=1), np.all(w < 0, axis=1)
    keep = up | down
    w = w[keep]
    z = np.einsum("ij,ij->i", w, p[triangles[keep], 2]) / w.sum(axis=1)
    k = np.clip(np.ceil(z), 0, nk).astype(np.int64)
    np.add.at(crossings, (i[keep], j[keep], k), np.where(up[keep], -1, 1))


# -- distance between surfaces ---------------------------------------------


def surface_samples(mesh: TriangleMesh, max_side: float) -> tuple[np.ndarray, np.ndarray]:
    """Sample points and the area (mm^2) each one stands for. See the module text, step 1.

    A quarter of a triangle's area goes to its centre and a quarter to each corner.
    """
    corners = mesh.points[mesh.triangles]
    sides = np.linalg.norm(corners - np.roll(corners, -1, axis=1), axis=2).max(axis=1)
    parts = np.maximum(np.ceil(sides / max_side), 1).astype(np.int64)
    area = np.linalg.norm(mesh.area_vectors(), axis=1)
    whole = parts == 1
    corner_area = np.bincount(
        mesh.triangles[whole].ravel(), np.repeat(area[whole] / 4, 3), len(mesh.points)
    )
    points, weights = [mesh.points, corners[whole].mean(axis=1)], [corner_area, area[whole] / 4]
    for n in np.unique(parts[~whole]):
        sel = parts == n
        for bary, share in _subdivision(int(n)):
            points.append(np.einsum("c,tcx->tx", bary, corners[sel]))
            weights.append(area[sel] * share)
    return np.concatenate(points), np.concatenate(weights)


def _subdivision(n: int):
    """Barycentric positions and area shares for a triangle divided into n^2 equal parts."""
    shares: dict[tuple[int, int], float] = {}
    for a in range(n):
        for b in range(n - a):
            cells = [[(a, b), (a + 1, b), (a, b + 1)]]
            if a + b < n - 1:
                cells.append([(a + 1, b), (a + 1, b + 1), (a, b + 1)])
            for cell in cells:
                centre = (sum(c[0] for c in cell), sum(c[1] for c in cell))
                for spot in [(3 * u, 3 * v) for u, v in cell] + [centre]:
                    shares[spot] = shares.get(spot, 0.0) + 1 / (4 * n * n)
    for (a, b), share in shares.items():
        u, v = a / (3 * n), b / (3 * n)
        yield np.array([1 - u - v, u, v]), share


def distance_to_surface(points: np.ndarray, mesh: TriangleMesh) -> np.ndarray:
    """Exact distance from each point to the nearest point of ``mesh``, never negative."""
    distance = vtkImplicitPolyDataDistance()
    distance.SetInput(to_polydata(mesh))
    out = vtkDoubleArray()
    distance.FunctionValue(numpy_to_vtk(np.ascontiguousarray(points), deep=True), out)
    return np.abs(vtk_to_numpy(out))


def weighted_percentile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    """Smallest value such that at least ``q`` percent of the weight is at or below it."""
    order = np.argsort(values)
    total = np.cumsum(weights[order])
    at = np.searchsorted(total, q / 100 * total[-1])
    return float(values[order][min(at, len(values) - 1)])


def surface_deviation(mesh: TriangleMesh, mask: Volume) -> Deviation:
    """Deviation between a mesh and the boundary of a mask, as the module text defines it."""
    target = mask_surface(mask)
    spacing = np.array(mask.spacing)
    gram = mask.direction.T @ mask.direction
    cubic = np.allclose(spacing, spacing[0], rtol=1e-6) and np.allclose(gram, np.eye(3), atol=1e-6)
    p95_mm, max_mm = [], []
    p95_voxels, max_voxels = [], []
    for source, other in ((mesh, target), (target, mesh)):
        points, area = surface_samples(source, 1.5 * spacing.max())
        mm = distance_to_surface(points, other)
        if cubic:  # both metrics then have the same nearest point
            voxels = mm / spacing[0]
        else:
            other_index = TriangleMesh(mask.patient_to_index(other.points), other.triangles)
            voxels = distance_to_surface(mask.patient_to_index(points), other_index)
        p95_mm.append(weighted_percentile(mm, area, 95))
        max_mm.append(float(mm.max()))
        p95_voxels.append(weighted_percentile(voxels, area, 95))
        max_voxels.append(float(voxels.max()))
    return Deviation(max(p95_mm), max(max_mm), max(p95_voxels), max(max_voxels))


# -- the gate ---------------------------------------------------------------


def _surface_fraction(mask: np.ndarray) -> float:
    """Share of the mask's voxels that have at least one face on the outside."""
    m = np.pad(mask, 1)
    core = m.copy()
    for axis in range(3):
        core &= np.roll(m, 1, axis) & np.roll(m, -1, axis)
    return 1.0 - core.sum() / m.sum()


def _crop(mask: Volume, mesh: TriangleMesh) -> Volume:
    """The part of the grid that holds the mask and the mesh, with a one-voxel margin."""
    where = [np.flatnonzero(mask.data.any(axis=ax)) for ax in ((1, 2), (0, 2), (0, 1))]
    lo = np.array([w[0] for w in where], dtype=np.float64)
    hi = np.array([w[-1] for w in where], dtype=np.float64)
    if len(mesh.points):
        index = mask.patient_to_index(mesh.points)
        lo, hi = np.minimum(lo, index.min(axis=0)), np.maximum(hi, index.max(axis=0))
    last = np.array(mask.shape) - 1
    lo = np.clip(np.floor(lo) - 1, 0, last).astype(int)
    hi = np.clip(np.ceil(hi) + 1, 0, last).astype(int)
    affine = mask.affine.copy()
    affine[:3, 3] = mask.index_to_patient(lo)
    part = mask.data[tuple(slice(a, b + 1) for a, b in zip(lo, hi, strict=True))]
    return Volume(data=part, affine=affine)


def check_roundtrip(
    mesh: TriangleMesh,
    labels: Volume,
    label: int,
    structure: str | None = None,
    limits: RoundTripLimits | None = None,
) -> RoundTripResult:
    """Gate 5 for one structure. ``labels`` is the label map the mesh was made from."""
    limits = limits or RoundTripLimits()
    selected = labels.data == label
    if not selected.any():
        raise ValueError(f"label {label} has no voxel, so there is nothing to compare with")
    mask = _crop(labels.with_data(selected), mesh)
    stats = mesh_stats(mesh)
    mask_volume = float(mask.data.sum() * mask.voxel_volume_mm3)
    change = 100.0 * (stats.signed_volume_mm3 - mask_volume) / mask_volume
    back = revoxelise(mesh, mask) if stats.n_triangles else np.zeros(mask.shape, dtype=bool)
    back_change = 100.0 * (float(back.sum()) - float(mask.data.sum())) / float(mask.data.sum())
    deviation = surface_deviation(mesh, mask) if stats.n_triangles else None
    thin = _surface_fraction(mask.data) >= limits.thin_surface_fraction
    volume_limit = limits.volume_change_thin_pct if thin else limits.volume_change_pct

    def gate(check: str, ok: bool, good: str, bad: str, **values) -> GateResult:
        return GateResult(
            gate=5,
            check=check,
            kind="hard",
            outcome=Outcome.PASS if ok else Outcome.FAIL,
            structure=structure,
            message=good if ok else bad,
            values=values,
        )

    gates = [
        gate(
            "mesh_watertight",
            stats.watertight,
            "The surface is closed.",
            "The surface is not closed.",
            open_edges=stats.open_edges,
            crowded_edges=stats.crowded_edges,
        ),
        gate(
            "mesh_faces_outward",
            stats.signed_volume_mm3 > 0,
            "The surface faces outwards.",
            "The surface faces inwards or encloses nothing.",
            signed_volume_mm3=stats.signed_volume_mm3,
        ),
        gate(
            "mesh_volume_change",
            max(abs(change), abs(back_change)) <= volume_limit,
            "The mesh keeps the volume of the mask within the limit.",
            "The volume of the mesh differs from the mask by more than the limit.",
            enclosed_change_pct=change,
            revoxelised_change_pct=back_change,
            limit_pct=volume_limit,
            thin_or_small=bool(thin),
        ),
    ]
    for name, words, limit in (
        ("p95", "95th-percentile", limits.deviation_p95_voxels),
        ("max", "maximum", limits.deviation_max_voxels),
    ):
        voxels = getattr(deviation, f"{name}_voxels") if deviation else None
        gates.append(
            gate(
                f"mesh_deviation_{name}",
                voxels is not None and voxels <= limit,
                f"The {words} distance between mesh and mask is within the limit.",
                f"The {words} distance between mesh and mask is above the limit or unknown.",
                deviation_mm=getattr(deviation, f"{name}_mm") if deviation else None,
                deviation_voxels=voxels,
                limit_voxels=limit,
            )
        )
    gates.append(
        GateResult(
            gate=5,
            check="mesh_self_intersection",
            kind="hard",
            outcome=Outcome.NOT_RUN,
            structure=structure,
            message="Whether the surface crosses itself was not checked.",
        )
    )
    return RoundTripResult(
        facts=MeshFacts(
            n_points=stats.n_points,
            n_triangles=stats.n_triangles,
            watertight=stats.watertight,
            mask_volume_mm3=mask_volume,
            mesh_volume_mm3=stats.signed_volume_mm3,
            volume_change_pct=change,
            deviation_p95_mm=deviation.p95_mm if deviation else None,
            deviation_max_mm=deviation.max_mm if deviation else None,
        ),
        gates=gates,
        deviation=deviation,
        revoxelised_volume_change_pct=back_change,
        thin_or_small=bool(thin),
    )
