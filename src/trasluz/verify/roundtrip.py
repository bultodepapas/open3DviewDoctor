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
   is found (vtkImplicitPolyDataDistance), once per unit. ``mm`` is the distance in
   patient space. ``voxels`` is the distance after every grid axis is divided by its
   effective voxel side: the scan's voxel, or the grid the labels were made on where
   that is coarser (``model_resolution_mm``). On a 0.6 x 0.6 x 5 mm grid an error of
   0.6 mm within the slice counts as one voxel, and so does an error of 5 mm across
   slices. The nearest point can differ between the two, so on such a grid one is
   not a multiple of the other.
3. The 95th percentile is weighted by surface area. It is computed in each
   direction (mesh to mask, mask to mesh) and the larger value is reported. The
   maximum is the largest value over both directions.

Why the model's grid counts. A label map copied from a 1.5 mm grid to a finer scan
has steps of 1.5 mm, and says nothing about where in a step the surface runs. A
limit in scan voxels would demand that the display mesh follows those steps. The
volume limits do not depend on the resolution; they protect thin structures.

Volume is checked twice: the volume the mesh encloses, and the voxels whose
centres lie inside the mesh after it is put back on the mask's grid.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import find_objects

from trasluz.core.gates import GateResult, Outcome
from trasluz.core.report import MeshFacts
from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh, mesh_stats
from trasluz.mesh.distance import (  # noqa: F401 - the last one for the experiments, which take it from here
    Distances,
    distance_to_surface,
    surface_samples,
    weighted_percentile,
)
from trasluz.mesh.voxelise import revoxelise, surface_fraction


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
    mean_mm: float = 0.0
    """Weighted by area; the larger of the two directions."""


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


# -- distance between surfaces ---------------------------------------------


def effective_voxel_mm(grid: Volume, model_resolution_mm: float | None) -> np.ndarray:
    """Per grid axis: the coarser of the scan's voxel and the grid the labels were made on."""
    return np.maximum(grid.spacing, model_resolution_mm or 0.0)


def surface_deviation(
    mesh: TriangleMesh, mask: Volume, model_resolution_mm: float | None = None
) -> Deviation:
    """Deviation between a mesh and the boundary of a mask, as the module text defines it."""
    target = mask_surface(mask)
    spacing = np.array(mask.spacing)
    voxel = effective_voxel_mm(mask, model_resolution_mm)
    gram = mask.direction.T @ mask.direction
    cubic = np.allclose(voxel, voxel[0], rtol=1e-6) and np.allclose(gram, np.eye(3), atol=1e-6)

    def in_voxels(points: np.ndarray) -> np.ndarray:
        return mask.patient_to_index(points) * (spacing / voxel)

    in_mm, in_voxel_sides = [], []
    for source, other in ((mesh, target), (target, mesh)):
        points, area = surface_samples(source, 1.5 * spacing.max())
        mm = distance_to_surface(points, other)
        if cubic:  # both metrics then have the same nearest point
            voxels = mm / voxel[0]
        else:
            other_voxels = TriangleMesh(in_voxels(other.points), other.triangles)
            voxels = distance_to_surface(in_voxels(points), other_voxels)
        in_mm.append(Distances.of(mm, area))
        in_voxel_sides.append(Distances.of(voxels, area))
    return Deviation(
        p95_mm=max(d.p95 for d in in_mm),
        max_mm=max(d.max for d in in_mm),
        p95_voxels=max(d.p95 for d in in_voxel_sides),
        max_voxels=max(d.max for d in in_voxel_sides),
        mean_mm=max(d.mean for d in in_mm),
    )


# -- the gate ---------------------------------------------------------------


def _crop(labels: Volume, label: int, box: tuple[slice, ...] | None, mesh: TriangleMesh) -> Volume:
    """The mask of one label on the part of the grid that holds it and the mesh, plus a voxel.

    ``box`` is where the label lies, when the caller knows it; the search is skipped.
    """
    if box is None:
        selected = labels.data == label
        where = [np.flatnonzero(selected.any(axis=ax)) for ax in ((1, 2), (0, 2), (0, 1))]
        if not len(where[0]):
            raise ValueError(f"label {label} has no voxel, so there is nothing to compare with")
        box = tuple(slice(int(w[0]), int(w[-1]) + 1) for w in where)
    lo = np.array([s.start for s in box], dtype=np.float64)
    hi = np.array([s.stop - 1 for s in box], dtype=np.float64)
    if len(mesh.points):
        index = labels.patient_to_index(mesh.points)
        lo, hi = np.minimum(lo, index.min(axis=0)), np.maximum(hi, index.max(axis=0))
    last = np.array(labels.shape) - 1
    lo = np.clip(np.floor(lo) - 1, 0, last).astype(int)
    hi = np.clip(np.ceil(hi) + 1, 0, last).astype(int)
    affine = labels.affine.copy()
    affine[:3, 3] = labels.index_to_patient(lo)
    part = labels.data[tuple(slice(a, b + 1) for a, b in zip(lo, hi, strict=True))]
    return Volume(data=part == label, affine=affine)


def label_boxes(labels: Volume) -> dict[int, tuple[slice, ...]]:
    """Where each label lies, found in one pass over the scan."""
    if labels.data.max() > 65535:
        return {}  # one entry per possible value would not fit; each label is then searched for
    found = find_objects(labels.data.astype(np.int32, copy=False))
    return {n: box for n, box in enumerate(found, start=1) if box is not None}


def check_roundtrips(
    meshes: Mapping[str, tuple[TriangleMesh, int]],
    labels: Volume,
    limits: RoundTripLimits | None = None,
    model_resolution_mm: float | None = None,
) -> dict[str, RoundTripResult]:
    """Gate 5 for many structures of one label map: ``{key: (mesh, label)}``."""
    boxes = label_boxes(labels)
    return {
        key: check_roundtrip(
            mesh,
            labels,
            label,
            key,
            limits,
            model_resolution_mm=model_resolution_mm,
            box=boxes.get(label),
        )
        for key, (mesh, label) in meshes.items()
    }


def check_roundtrip(
    mesh: TriangleMesh,
    labels: Volume,
    label: int,
    structure: str | None = None,
    limits: RoundTripLimits | None = None,
    *,
    model_resolution_mm: float | None = None,
    box: tuple[slice, ...] | None = None,
) -> RoundTripResult:
    """Gate 5 for one structure. ``labels`` is the label map the mesh was made from.

    ``model_resolution_mm`` is the grid the labels were made on, None when unknown.
    """
    limits = limits or RoundTripLimits()
    mask = _crop(labels, label, box, mesh)
    stats = mesh_stats(mesh)
    mask_volume = float(mask.data.sum() * mask.voxel_volume_mm3)
    change = 100.0 * (stats.signed_volume_mm3 - mask_volume) / mask_volume
    back = revoxelise(mesh, mask) if stats.n_triangles else np.zeros(mask.shape, dtype=bool)
    back_change = 100.0 * (float(back.sum()) - float(mask.data.sum())) / float(mask.data.sum())
    deviation = surface_deviation(mesh, mask, model_resolution_mm) if stats.n_triangles else None
    thin = surface_fraction(mask.data) >= limits.thin_surface_fraction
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
                voxel_mm=[float(v) for v in effective_voxel_mm(mask, model_resolution_mm)],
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
