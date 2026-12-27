"""A structure whose whole shape comes from another series than the rest.

A model can draw a long structure such as a muscle beside the spine differently from one slice to the
next, and very differently in another series. Then the two must not be mixed, but one of them can
still be right by itself.

The rule. A structure takes its shape from another series when all of this holds:

a. that series covers it (``MIN_COVERED`` of its voxels in the chosen series);
b. it is clearly longer one way than the others, that series cuts it across, and the chosen one
   does not;
c. the two outlines are farther apart than the limit for mixing them.

Nothing here says which outline is right, and the direction of the slices is a weak reason. On 48
muscles cut from thin masks, slices 4.5 mm apart across the muscle were about as good as slices along
it (0.35 against 0.39 mm for the iliopsoas, 0.39 against 0.36 mm for the back muscles), and worse in
all 48 once they lay 1 mm off. A gain can only come from a model that reads the structure better in
that plane, which has not been measured.

The shape is made on that series' own grid, checked there by gate 5 against that series' own labels,
and then moved by the registration. Its tier and its reasons are those of that series.

Off unless a caller asks for it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import DisplayParameters, TriangleMesh, build_meshes
from trasluz.prepare import (
    can_refine,
    interpolate_labels,
    needs_filling,
    refine_labels,
    slice_axis_of,
)
from trasluz.verify.roundtrip import RoundTripResult, check_roundtrips

from .companions import Companion, FuseRecord
from .register import Registration

#: Share of the structure, as the chosen series shows it, that the other series must cover.
MIN_COVERED = 0.95
#: How many times longer than wide a structure must be before "across" means something.
MIN_ELONGATION = 2.0
#: Slices cut a structure across when their normal is within this angle of its length.
MAX_ACROSS_DEG = 45.0


class SourceChoice(BaseModel):
    """Which series gives a structure its shape, and why."""

    model_config = ConfigDict(extra="forbid")

    label: int
    stack_id: str | None = Field(description="None: the chosen series, like the rest.")
    reason: str
    elongation: float = Field(description="Length against width, from the spread of its voxels.")
    chosen_deg: float = Field(description="Between its length and the normal of the chosen slices.")
    other_deg: float | None = None
    covered: float | None = None
    apart_mm: float | None = None


@dataclass(frozen=True)
class MovedShape:
    """A surface made from one series, in the coordinates of another."""

    mesh: TriangleMesh
    """LPS mm of the chosen series."""
    stack_id: str
    voxel_mm: tuple[float, float, float]
    """Of the series that gave the shape: the tier follows from it."""
    volume_mm3: float
    """Of its voxels in that series."""
    check: RoundTripResult
    """Gate 5 on that series' own grid, before the surface was moved."""


def length_of(labels: Volume, value: int) -> tuple[np.ndarray, float]:
    """The direction in which a structure is longest (LPS), and length against width."""
    at = np.argwhere(labels.data == value)
    points = labels.index_to_patient(at)
    # A voxel is a box, not a point: without its own extent a single slice would have no width.
    own = labels.affine[:3, :3] @ labels.affine[:3, :3].T / 12
    spread, axes = np.linalg.eigh(np.cov(points.T, bias=True) + own if len(at) > 1 else own)
    return axes[:, 2], float(np.sqrt(spread[2] / spread[1]))


def _normal(volume: Volume) -> np.ndarray:
    axis = slice_axis_of(volume)
    normal = np.cross(*(volume.affine[:3, a] for a in range(3) if a != axis))
    return normal / np.linalg.norm(normal)


def _angle(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.degrees(np.arccos(np.clip(abs(a @ b), 0, 1))))


def choose_sources(
    labels: Volume,
    companions: Sequence[Companion],
    found: Mapping[str, Registration],
    record: FuseRecord,
) -> list[SourceChoice]:
    """One row per structure. ``found``: the accepted registrations, by stack."""
    images = {c.stack_id: c for c in companions if c.stack_id in found and found[c.stack_id].accepted}
    rows = []
    for value in (int(v) for v in np.unique(labels.data) if v):
        length, elongation = length_of(labels, value)
        here = _angle(length, _normal(labels))
        said = [s for s in record.structures if s.label == value and s.stack_id in images]
        best, reason = None, "no other series shows it"
        for s in said:
            c = images[s.stack_id]
            there = _angle(found[s.stack_id].matrix[:3, :3] @ length, _normal(c.image))
            if elongation < MIN_ELONGATION:
                reason = "not clearly longer one way"
            elif here <= MAX_ACROSS_DEG:
                reason = "the chosen series cuts it across"
            elif there > MAX_ACROSS_DEG:
                reason = "the other series does not cut it across"
            elif s.covered < MIN_COVERED or s.apart_mm is None:
                reason = "the other series does not cover it"
            elif s.apart_mm <= record.limit_mm:
                reason = "the two series agree"
            elif best is None or there < best[1]:
                best = (s, there)
        row = {"label": value, "elongation": elongation, "chosen_deg": here}
        if best is None:
            rows.append(SourceChoice(stack_id=None, reason=reason, **row))
            continue
        s, there = best
        rows.append(
            SourceChoice(
                stack_id=s.stack_id,
                reason="cut across by the other series, and drawn differently by the two",
                other_deg=there,
                covered=s.covered,
                apart_mm=s.apart_mm,
                **row,
            )
        )
    return rows


def shapes_from(
    companion: Companion,
    values: Sequence[int],
    table: StructureTable,
    found: Registration,
    *,
    model_mm: float | None,
    spacing_mm: float = 1.0,
) -> dict[int, MovedShape]:
    """The surfaces of ``values`` from this series alone, by the steps every structure goes through.

    All its labels take part, so neighbours keep their common border; only ``values`` come back.
    """
    labels, outline, grid_mm = companion.labels, None, model_mm
    if can_refine(companion.image, model_mm):
        fine = refine_labels(companion.image, labels, model_mm, keep=companion.keep)
        labels, outline, grid_mm = fine.labels, fine.outline, None
    filled, near = None, outline
    if needs_filling(labels, spacing_mm):
        full = interpolate_labels(labels, target_spacing_mm=spacing_mm, outline=outline)
        filled, near = full.volume, full.outline
    display = DisplayParameters(model_resolution_mm=grid_mm)
    built = build_meshes(labels, table, display, filled=filled, outline=near)
    wanted = {
        k: m for k, m in built.meshes.items() if m.structure.label in set(values)
    }
    checked = check_roundtrips(
        {k: (m.display, m.structure.label) for k, m in wanted.items()},
        labels,
        model_resolution_mm=grid_mm,
    )
    back = np.linalg.inv(found.matrix)
    out = {}
    for key, m in wanted.items():
        value = m.structure.label
        mesh = m.display
        out[value] = MovedShape(
            mesh=TriangleMesh(mesh.points @ back[:3, :3].T + back[:3, 3], mesh.triangles),
            stack_id=companion.stack_id,
            voxel_mm=tuple(float(s) for s in labels.spacing),
            volume_mm3=float((labels.data == value).sum() * labels.voxel_volume_mm3),
            check=checked[key],
        )
    return out


__all__ = ["MovedShape", "SourceChoice", "choose_sources", "length_of", "shapes_from"]
