"""Other series of the study that show the same anatomy across the slices of the chosen one.

Thick slices are sharp within themselves and say little about what lies between them. A series
taken in another plane is sharp just there. Each such series is segmented by itself, on its own
images (its labels are then a second opinion; labels carried across would only repeat the first).
It is registered to the chosen series, or refused. Then every structure is compared on the slices
of the chosen series: where the two drawings differ by more than two such drawings may (``APART_VOXELS``), the
second series is not used for it and the difference is reported.

What a second series adds to the shape is decided in ``trasluz.prepare``: only between the
slices, and only for a structure whose hidden slices are predicted better with it than without.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.gates import GateResult, Outcome
from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume
from trasluz.ingest.records import StudyRecord
from trasluz.prepare import SideView, can_refine, filled_grid, refine_labels, slice_axis_of
from trasluz.prepare.holdout import outline_length_mm
from trasluz.triage import TriageRecord

from .register import MAX_DISAGREEMENT_MM, MAX_SHIFT_MM, MAX_TURN_DEG, register
from .view import side_view

#: Between the slice directions of two series that complement each other.
MIN_ANGLE_DEG = 45.0
#: Between the slice directions of two series in the same plane.
MAX_PARALLEL_DEG = 20.0
#: A series with fewer slices is too narrow a view.
MIN_SLICES = 8
#: Outlines from two series may be this many voxels of the model apart: each is right to about one,
#: and they are drawn independently.
APART_VOXELS = 2**0.5
#: One series per plane, so two at most.
MAX_COMPANIONS = 2
#: Share of a structure's outline the second series must cover before the two are compared.
MIN_COVERED = 0.25


class SeriesFuse(BaseModel):
    """One other series and where it lies in the chosen one."""

    model_config = ConfigDict(extra="forbid")

    stack_id: str
    used: bool
    reason: str = Field(description="'ok', or why the registration was refused.")
    disagreement_mm: float = Field(
        description="How far registrations on halves of the slices differ from the one on all."
    )
    shift_mm: float
    turn_deg: float
    labels_from_before: bool = Field(
        default=False, description="True: an earlier run had segmented it in the same way."
    )


class StructureFuse(BaseModel):
    """How two series agree about one structure, on the slices of the chosen one."""

    model_config = ConfigDict(extra="forbid")

    label: int
    stack_id: str
    covered: float = Field(description="Share of its voxels that the other series covers.")
    apart_mm: float | None = Field(
        description="Mean distance between the two outlines. None: not covered enough, or absent."
    )
    offered: bool = Field(description="False: not given to the filling of the gaps.")


class FuseRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "0.1"
    limit_mm: float = Field(description="Outlines farther apart than this disagree.")
    series: list[SeriesFuse]
    structures: list[StructureFuse]


@dataclass(frozen=True)
class Companion:
    stack_id: str
    image: Volume
    labels: Volume
    """Made from ``image`` by the same task as the chosen series' labels, so the numbers match."""
    keep: Collection[int] = ()
    """Labels whose outline is not moved to the edges of ``image`` (``prepare.left_as_drawn``)."""


def limits() -> dict[str, float | int]:
    """For the record of a run."""
    return {
        "min_angle_deg": MIN_ANGLE_DEG,
        "min_slices": MIN_SLICES,
        "max_companions": MAX_COMPANIONS,
        "max_shift_mm": MAX_SHIFT_MM,
        "max_turn_deg": MAX_TURN_DEG,
        "max_apart_model_voxels": APART_VOXELS,
        "max_registration_disagreement_mm": MAX_DISAGREEMENT_MM,
    }


def choose_companions(study: StudyRecord, choice: TriageRecord, chosen: str) -> list[str]:
    """Stacks in other planes, one per plane, the same kind of image first, then the finest.

    Only what triage lists as fusible with the primary stack, so nothing when a person chose
    another one by hand.
    """
    if chosen != choice.primary:
        return []
    first, stack = study.stack(chosen)
    normals, found = [_normal(stack)], []
    offered = [study.stack(i) for i in choice.fusion]
    offered = [
        (s, k)
        for s, k in offered
        if k.usable and k.volume_file and k.n_slices >= MIN_SLICES and not (s.localizer or s.reformat)
    ]
    offered.sort(
        key=lambda o: (o[0].sequence != first.sequence, np.prod(o[1].voxel_size_mm), o[1].stack_id)
    )
    for _, k in offered:
        turned = _normal(k)
        apart = np.degrees([np.arccos(np.clip(abs(turned @ n), 0, 1)) for n in normals])
        if apart.min() >= MIN_ANGLE_DEG and len(found) < MAX_COMPANIONS:
            normals.append(turned)
            found.append(k.stack_id)
    return found


def choose_judge(study: StudyRecord, choice: TriageRecord, chosen: str) -> str | None:
    """A series in the plane of the chosen one, with another contrast if there is one: its noise
    is its own, so it can say whether an outline drawn on the first follows an edge or noise."""
    if chosen != choice.primary:
        return None
    first, stack = study.stack(chosen)
    normal, found = _normal(stack), []
    for name in choice.fusion:
        s, k = study.stack(name)
        if not (k.usable and k.volume_file) or k.n_slices < MIN_SLICES or s.localizer or s.reformat:
            continue
        if np.degrees(np.arccos(np.clip(abs(_normal(k) @ normal), 0, 1))) <= MAX_PARALLEL_DEG:
            found.append((s.sequence == first.sequence, float(np.prod(k.voxel_size_mm)), name))
    return min(found)[2] if found else None


def _normal(stack) -> np.ndarray:
    affine = np.array(stack.affine_lps)[:3, :3]
    axis = int(np.argmax(np.linalg.norm(affine, axis=0)))
    normal = np.cross(*(affine[:, a] for a in range(3) if a != axis))
    return normal / np.linalg.norm(normal)


def side_views(
    image: Volume,
    labels: Volume,
    companions: Sequence[Companion],
    spacing_mm: float,
    model_mm: float | None,
) -> tuple[list[SideView], FuseRecord]:
    """``labels`` as the surfaces are made from them, on the grid of ``image``."""
    limit = APART_VOXELS * (model_mm or max(sorted(image.spacing)[:2]))
    grid = filled_grid(labels, spacing_mm)
    axis = slice_axis_of(labels)
    series, structures, views = [], [], []
    for c in companions:
        found = register(image, c.image, labels.data > 0)
        series.append(
            SeriesFuse(
                stack_id=c.stack_id,
                used=found.accepted,
                reason=found.reason,
                disagreement_mm=found.disagreement_mm,
                shift_mm=found.shift_mm,
                turn_deg=found.turn_deg,
            )
        )
        if not found.accepted:
            continue
        own, outline = c.labels, None
        if can_refine(c.image, model_mm):
            fine = refine_labels(c.image, c.labels, model_mm, keep=c.keep)
            own, outline = fine.labels, fine.outline
        view = side_view(own, outline, found.matrix, grid, spacing_mm)
        rows = [_agreement(labels, view, axis, v, c.stack_id, limit) for v in _values(labels)]
        structures += rows
        views.append(_only(view, [r.label for r in rows if r.offered]))
    return views, FuseRecord(limit_mm=limit, series=series, structures=structures)


def _values(labels: Volume) -> list[int]:
    return [int(v) for v in np.unique(labels.data) if v]


def _agreement(labels, view: SideView, axis: int, value: int, name: str, limit: float) -> StructureFuse:
    n = view.labels.shape[axis] // labels.shape[axis]
    on_slices = [slice(None)] * 3
    on_slices[axis] = slice(n // 2, None, n)
    seen = view.weight.data[tuple(on_slices)] > 0
    here, there = labels.data == value, view.labels.data[tuple(on_slices)] == value
    covered = float((here & seen).sum() / here.sum())
    apart = None
    if covered >= MIN_COVERED and (there & seen).any():
        pitch = tuple(s for a, s in enumerate(labels.spacing) if a != axis)
        part, differs = np.moveaxis(here & seen, axis, 0), (here != there) & seen
        length = sum(outline_length_mm(p, pitch) for p in part if p.any())
        apart = float(differs.sum() * pitch[0] * pitch[1] / length)
    return StructureFuse(
        label=value,
        stack_id=name,
        covered=covered,
        apart_mm=apart,
        offered=apart is not None and apart <= limit,
    )


def _only(view: SideView, values: list[int]) -> SideView:
    kept = np.isin(view.labels.data, values)
    return SideView(
        view.labels.with_data(np.where(kept, view.labels.data, 0).astype(view.labels.data.dtype)),
        view.outline,
        view.weight,
    )


def check_agreement(record: FuseRecord, table: StructureTable) -> list[GateResult]:
    """Two series that draw a structure differently: measured and said. It does not lower the state.

    Against a truth, outlines farther apart went with an error larger by 0.1 mm at most, and no bone
    or disc there reached the limit, so nothing shows that a structure beyond it is drawn wrongly
    (experiments/thick-slice/README.md). Slices that run along a surface show it worse than slices
    that cross it, so some difference is expected. What it does change is the shape: the other
    series is not used for that structure.
    """
    out = []
    for s in record.structures:
        if s.apart_mm is None:
            continue
        differs = s.apart_mm > record.limit_mm
        out.append(
            GateResult(
                gate=3,
                check="second_series",
                kind="soft",
                outcome=Outcome.PASS,
                structure=table.by_label(s.label).key,
                message="A second series of this study shows a different outline. "
                "This is recorded and does not lower the state."
                if differs
                else "A second series of this study shows the same outline.",
                values={
                    "stack": s.stack_id,
                    "differs": differs,
                    "apart_mm": round(s.apart_mm, 3),
                    "limit_mm": record.limit_mm,
                    "covered": round(s.covered, 3),
                },
            )
        )
    return out
