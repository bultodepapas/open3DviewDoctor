"""Image analysis before any modelling: what each series can say about each structure."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from trasluz.verify.image_edges import edge_agreement, outline_points

from .case import Case, View

#: How far inside and outside an outline the image is read for the direction of its edge, in mm.
BESIDE_MM = 1.5
WEAK_EDGE = 0.10
FEW_SLICES = 4


@dataclass(frozen=True)
class ViewFacts:
    id: str
    direction: str
    sequence: str | None
    home: bool
    slices: int
    pixel_mm: float
    interval_mm: float
    noise: float
    """Grain of the image against its range (0 to 1): small is clean."""
    registered: bool
    reason: str
    shift_mm: float
    turn_deg: float
    disagreement_mm: float


@dataclass(frozen=True)
class Seen:
    """One structure in one series, as the segmentation model outlined it."""

    view: str
    slices: int
    across_mm: float
    """Length along the normal of the slices."""
    on_edge: float | None
    by_chance: float | None
    offset_mm: float | None
    brighter_outside: float | None
    """Share of the outline where the image is brighter outside than inside."""
    contrast: float | None
    """Difference across the outline against the grain of the image."""


@dataclass(frozen=True)
class StructureFacts:
    key: str
    label: int
    seen: tuple[Seen, ...]
    touches: tuple[str, ...]
    hints: tuple[str, ...]


@dataclass(frozen=True)
class Survey:
    views: tuple[ViewFacts, ...]
    structures: tuple[StructureFacts, ...]


def grain(view: View) -> float:
    """Median size of what a 3 x 3 median within the slice takes away, against the image's range."""
    data = view.image.data.astype(np.float32)
    size = [1 if a == view.axis else 3 for a in range(3)]
    middle = tuple(slice(n // 4, n - n // 4) for n in data.shape)
    part = data[middle]
    rough = np.median(np.abs(part - ndimage.median_filter(part, size=size)))
    low, high = np.percentile(part, [1, 99])
    return float(1.4826 * rough / max(high - low, 1e-6))


def _beside(view: View, points: np.ndarray, normals: np.ndarray) -> tuple[float, float] | None:
    if len(points) < 50:
        return None
    turn = np.linalg.inv(view.image.affine)[:3, :3]

    def read(mm: float) -> np.ndarray:
        at = view.image.patient_to_index(points) + (normals * mm) @ turn.T
        return ndimage.map_coordinates(view.soft.data, at.T, order=1, mode="nearest")

    step = read(BESIDE_MM) - read(-BESIDE_MM)
    low, high = np.percentile(view.soft.data, [1, 99])
    return float((step > 0).mean()), float(np.median(np.abs(step)) / max(grain(view) * (high - low), 1e-6))


def _seen(case: Case, view: View, label: int) -> Seen | None:
    where = np.argwhere(view.labels.data == label)
    if not len(where):
        return None
    slices = len(np.unique(where[:, view.axis]))
    points, normals = outline_points(view.labels, label, step_mm=case.model_mm)
    edges = edge_agreement(view.soft, points, normals, blurred=True) if len(points) else None
    side = _beside(view, points, normals)
    return Seen(
        view=view.id,
        slices=slices,
        across_mm=float(slices * view.interval_mm),
        on_edge=None if edges is None else edges.on_edge,
        by_chance=None if edges is None else edges.displaced,
        offset_mm=None if edges is None else edges.offset_mm,
        brighter_outside=None if side is None else side[0],
        contrast=None if side is None else side[1],
    )


def _touches(case: Case, label: int) -> tuple[str, ...]:
    data = case.home.labels.data
    box = ndimage.find_objects((data == label).astype(np.uint8))
    if not box or box[0] is None:
        return ()
    room = tuple(slice(max(b.start - 2, 0), b.stop + 2) for b in box[0])
    part = data[room]
    near = ndimage.binary_dilation(part == label, iterations=2) & (part != label) & (part != 0)
    values, counts = np.unique(part[near], return_counts=True)
    order = np.argsort(-counts)[:4]
    return tuple(case.names.get(int(values[i]), f"label_{int(values[i])}") for i in order)


def _hints(case: Case, seen: tuple[Seen, ...]) -> tuple[str, ...]:
    hints = []
    home = next((s for s in seen if s.view == case.home.id), None)
    if home is None:
        return ("not_in_home_series",)
    if home.slices < FEW_SLICES:
        hints.append("few_slices")
    if home.on_edge is None:
        hints.append("too_small_to_judge")
    elif home.on_edge - (home.by_chance or 0) < WEAK_EDGE:
        hints.append("edge_weak")
    if home.brighter_outside is not None and 0.3 < home.brighter_outside < 0.7:
        hints.append("edge_goes_both_ways")
    others = [s for s in seen if s.view != case.home.id and case.moved(s.view).accepted]
    if any(s.on_edge is not None for s in others):
        hints.append("another_series_can_judge")
    if any(s.slices >= FEW_SLICES for s in others):
        hints.append("another_series_can_fill")
    return tuple(hints)


def survey(case: Case) -> Survey:
    views = []
    for v in case.views:
        m = case.moved(v.id)
        views.append(
            ViewFacts(
                v.id, v.direction, v.sequence, v.id == case.home.id, v.image.shape[v.axis],
                v.pixel_mm, v.interval_mm, grain(v), m.accepted, m.reason, m.shift_mm, m.turn_deg,
                m.disagreement_mm,
            )
        )  # fmt: skip
    structures = []
    for label, key in case.names.items():
        seen = tuple(s for s in (_seen(case, v, label) for v in case.views) if s is not None)
        if seen:
            structures.append(StructureFacts(key, label, seen, _touches(case, label), _hints(case, seen)))
    return Survey(tuple(views), tuple(structures))
