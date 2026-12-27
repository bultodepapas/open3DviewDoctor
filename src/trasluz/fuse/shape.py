"""One structure at a time, for the modelling workspace: a mask in, arrays in LPS millimetres out.

The same rules as the pipeline, with the choices left to the caller. What comes out is a candidate:
nothing here says that a shape is measured, the gates do.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import DisplayParameters, TriangleMesh, build_meshes
from trasluz.prepare import interpolate_labels, needs_filling, refine_labels
from trasluz.prepare.refine import Refined, RefineParameters
from trasluz.verify.image_edges import EdgeAgreement, edge_agreement, outline_points, surface_points

from .companions import Companion, FuseRecord, side_views
from .register import register


@dataclass(frozen=True)
class Shape:
    mesh: TriangleMesh
    """Points in LPS mm."""
    record: FuseRecord | None
    """How the other series were registered and how they agree. None when none was given."""
    others_used: bool
    """False also when they did not predict hidden slices better."""


def _one(mask: Volume) -> Volume:
    return mask.with_data((mask.data != 0).astype(np.uint8))


def refine_mask(
    image: Volume, mask: Volume, model_mm: float, *, reach_mm: float | None = None, edge: str = "read"
) -> Refined:
    """``reach_mm``: how far the outline may move from the mask. ``edge``: ``read``,
    ``brighter_outside`` or ``darker_outside``."""
    reach = RefineParameters.reach_voxels if reach_mm is None else reach_mm / model_mm
    if not 0 < reach <= 2:
        raise ValueError("an outline may move by up to two voxels of the model, and by more than none")
    if edge not in ("read", "brighter_outside", "darker_outside"):
        raise ValueError(f"unknown edge model {edge!r}")
    return refine_labels(image, _one(mask), model_mm, RefineParameters(reach_voxels=reach, edge=edge))


def outline_of(refined: Refined) -> tuple[np.ndarray, np.ndarray]:
    """Points on the refined outline and outward normals, both n x 3."""
    return outline_points(refined.labels, 1, refined.outline)


def surface_of(
    image: Volume,
    refined: Refined,
    others: Sequence[Companion] = (),
    *,
    spacing_mm: float = 1.0,
) -> Shape:
    """The surface without voxel steps. ``others``: masks drawn on other series of the study."""
    labels, outline = refined.labels, refined.outline
    filled, record, used = None, None, False
    if needs_filling(labels, spacing_mm):
        views = []
        if others:
            others = [Companion(c.stack_id, c.image, _one(c.labels)) for c in others]
            views, record = side_views(
                image, labels, others, spacing_mm, refined.record.model_resolution_mm
            )
        full = interpolate_labels(
            labels, target_spacing_mm=spacing_mm, outline=outline, others=views
        )
        filled, outline = full.volume, full.outline
        used = full.record.structures[0].other_series
    names = {"clinical_name": "s", "name_en": "s", "name_es": "s", "model": "-"}
    table = StructureTable(structures=[Structure(label=1, key="s", **names)])
    built = build_meshes(labels, table, DisplayParameters(), filled=filled, outline=outline)
    return Shape(built.meshes["s"].display, record, used)


def agreement_of(
    image: Volume, mesh: TriangleMesh, matrix: np.ndarray | None = None
) -> EdgeAgreement | None:
    """How much of a surface lies on an edge of ``image``. ``matrix``: from the surface's LPS to the
    image's (``register``), for a series that had no part in the surface."""
    points, normals = surface_points(mesh)
    if matrix is not None:
        points, normals = points @ matrix[:3, :3].T + matrix[:3, 3], normals @ matrix[:3, :3].T
    return edge_agreement(image, points, normals)


__all__ = [
    "Companion",
    "Shape",
    "agreement_of",
    "outline_of",
    "refine_mask",
    "register",
    "surface_of",
]
