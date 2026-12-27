"""Choose the stack to reconstruct from, by rules on the ingest record alone.

The points below rank the stacks of one study against each other. They are starting values set by
hand, not measured, and they say nothing about the quality of a study.
"""

from __future__ import annotations

import numpy as np

from ..core.gates import Outcome
from ..core.structures import Tier
from ..ingest import WITHOUT_IMAGE, SeriesRecord, StackRecord, StudyRecord
from ..ingest.tolerances import FEW_SLICES
from .records import Candidate, TriageRecord

TIER_A_VOXEL_MM = 1.25
#: Spacing computed from rounded positions may exceed the limit by less than this.
_ROUNDING_MM = 0.005

_TIER_A_POINTS = 100.0  # outweighs everything else together: tier A always ranks first
_FULL_STACK_SLICES = 15
#: Preference among MR contrasts for the primary. Fat-suppressed and diffusion images show less
#: bone and more distortion, so they support a model rather than carry it.
_CONTRAST_POINTS = {
    "T2": 10.0,
    "T1": 9.0,
    "PD": 7.0,
    "T2*": 5.0,
    "FLAIR": 4.0,
    "STIR": 3.0,
    "TOF": 2.0,
    "DWI": -60.0,  # carries a model only when nothing else of its tier can
}
_UNKNOWN_CONTRAST_POINTS = 5.0
#: Sagittal slices of a spine carry the model whatever the other planes offer. "coverage" is counted
#: along the slice axis, which for sagittal slices is the width of the body and says nothing of how
#: much of the spine is in the picture, and the spine model is made for sagittal slices. The number
#: is the most another stack can lead by on coverage (30), slices (20) and plane (10) together.
_SPINE_SAGITTAL_POINTS = 60.0
#: A stack with fewer slices, or less depth, may support a model but never carries one: most of any
#: structure would lie outside it. The number is that of the check ``slab_depth`` in gate 1.
MIN_SLICES_TO_CARRY = FEW_SLICES
MIN_DEPTH_MM = 10.0
#: A series that may be computed from others ranks below every other stack of its tier.
_POSSIBLY_COMPUTED_POINTS = -60.0
#: PET, ultrasound, screenshots and projections do not give a volume of the anatomy.
_ANATOMY = frozenset({"CT", "MR"})
_NOT_FOR_FUSION = frozenset({"DWI"})


def limits() -> dict[str, float | int]:
    """What a stack must have to carry a model and to reach tier A, for the record of a run."""
    return {
        "tier_a_voxel_mm": TIER_A_VOXEL_MM,
        "min_slices_to_carry": MIN_SLICES_TO_CARRY,
        "min_depth_mm": MIN_DEPTH_MM,
    }


def triage(study: StudyRecord) -> TriageRecord:
    """Score every stack, choose one primary, and state the best tier the study can support."""
    without_image = study.skipped.get(WITHOUT_IMAGE, 0)
    stop = next((g for g in study.study_gates if g.stops_pipeline), None)
    if stop is not None:
        return TriageRecord(reason=stop.message, n_objects_without_image=without_image)

    pairs = study.stacks()
    refusals = {k.stack_id: r for s, k in pairs if (r := rejection(s, k)) is not None}
    usable = [(s, k) for s, k in pairs if k.stack_id not in refusals]
    candidates = [_score(s, k, usable) for s, k in usable]
    candidates.sort(key=lambda c: (-c.score, c.stack_id))
    rejected = [Candidate(stack_id=i, role="rejected", reason=r) for i, r in refusals.items()]

    if not candidates:
        return _nothing_usable(pairs, rejected, without_image)
    best = next((c for c in candidates if can_carry(study.stack(c.stack_id)[1])), None)
    if best is None:
        return TriageRecord(
            reason=f"Every stack that passed the checks is a thin slab, with fewer than "
            f"{MIN_SLICES_TO_CARRY} slices or less than {MIN_DEPTH_MM:g} mm deep, so none was chosen.",
            candidates=candidates + rejected,
            n_objects_without_image=without_image,
        )
    best.role = "primary"
    candidates.sort(key=lambda c: c.role != "primary")  # stable: the rest keep their order
    chosen = study.stack(best.stack_id)
    for c in candidates[1:]:
        c.role = "fusion" if _can_fuse(chosen, study.stack(c.stack_id)) else "alternative"
    return TriageRecord(
        primary=best.stack_id,
        fusion=[c.stack_id for c in candidates if c.role == "fusion"],
        best_possible_tier=best.best_tier,
        to_scale=best.to_scale,
        reason=best.reason,
        candidates=candidates + rejected,
        n_objects_without_image=without_image,
    )


def rejection(series: SeriesRecord, stack: StackRecord) -> str | None:
    """Why this stack cannot be used, or None."""
    if series.localizer:
        return "This is a localizer, a planning view and not a volume."
    if series.reformat:
        return "These images were computed from another series; the original slices are needed."
    if series.source == "dicom" and series.modality not in _ANATOMY:
        return "Only CT and MR series are used; this one is of another kind."
    if not stack.usable:
        failed = [g for g in stack.gates if g.stops_pipeline]
        return failed[0].message if failed else "The stack did not pass the geometry checks."
    if stack.voxel_size_mm is None or stack.shape is None:
        return "The stack has no known geometry."
    return None


def can_carry(stack: StackRecord) -> bool:
    """Deep enough to be the stack a model is built from."""
    return stack.n_slices >= MIN_SLICES_TO_CARRY and _depth_mm(stack) >= MIN_DEPTH_MM


def best_tier(stack: StackRecord) -> tuple[Tier, str]:
    """The documented rule: largest voxel side up to 1.25 mm gives A, anything else B."""
    side = stack.largest_voxel_side_mm or float("inf")
    if not stack.scale_confirmed:
        return (
            Tier.B,
            "The scale of the images is not confirmed, so a model would be tier B and not to scale.",
        )
    if side > TIER_A_VOXEL_MM + _ROUNDING_MM:
        return Tier.B, (
            f"The largest voxel side is {side:.2f} mm, above the {TIER_A_VOXEL_MM} mm limit of tier A, "
            "so the shape between slices is filled in."
        )
    if stack.tier_cap is not None and stack.tier_cap is not Tier.A:
        why = next(
            (
                g.message
                for g in stack.gates
                if g.outcome is not Outcome.PASS and g.values.get("caps_tier")
            ),
            "A geometry check limits the detail.",
        )
        return (
            stack.tier_cap,
            f"The voxels are small enough for tier A, but the best tier is B: {_lower_first(why)}",
        )
    return (
        Tier.A,
        f"The largest voxel side is {side:.2f} mm, within the {TIER_A_VOXEL_MM} mm limit of tier A.",
    )


def _lower_first(sentence: str) -> str:
    return sentence[:1].lower() + sentence[1:]


def _depth_mm(stack: StackRecord) -> float:
    """Extent along the slice axis, or the shortest extent when that axis is not known."""
    extents = [n * v for n, v in zip(stack.shape, stack.voxel_size_mm, strict=True)]
    return extents[stack.slice_axis] if stack.slice_axis is not None else min(extents)


def _score(
    series: SeriesRecord, stack: StackRecord, usable: list[tuple[SeriesRecord, StackRecord]]
) -> Candidate:
    tier, reason = best_tier(stack)
    deepest = max(_depth_mm(k) for _, k in usable)
    finest = min(k.largest_voxel_side_mm for _, k in usable)
    points = {
        "tier": _TIER_A_POINTS if tier is Tier.A else 0.0,
        "coverage": 30 * _depth_mm(stack) / deepest,
        "sampling": 30 * finest / stack.largest_voxel_side_mm,
        "slices": 20 * min(1.0, stack.n_slices / _FULL_STACK_SLICES),
    }
    if series.modality == "MR":
        points["contrast"] = _CONTRAST_POINTS.get(series.sequence, _UNKNOWN_CONTRAST_POINTS)
        points["plane"] = _plane_points(series, stack, usable)
    if any(g.check == "possibly_computed" for g in stack.gates):
        points["possibly_computed"] = _POSSIBLY_COMPUTED_POINTS
    points = {name: round(value, 2) for name, value in points.items()}
    return Candidate(
        stack_id=stack.stack_id,
        role="alternative",
        best_tier=tier,
        to_scale=stack.scale_confirmed,
        score=round(sum(points.values()), 2),
        points=points,
        reason=reason,
    )


def _plane_points(
    series: SeriesRecord, stack: StackRecord, usable: list[tuple[SeriesRecord, StackRecord]]
) -> float:
    """Up to 10 for the plane most series were taken in, and more for sagittal slices of a spine.

    Series, not stacks, are counted: one series split into five angled groups is one series.
    """
    per_plane: dict[str | None, set[str]] = {}
    for s, k in usable:
        per_plane.setdefault(k.orientation, set()).add(s.series_id)
    support = 10 * len(per_plane[stack.orientation]) / max(len(v) for v in per_plane.values())
    spine = series.spine or (series.body_part or "").startswith(("spine", "sacrum"))
    return support + (_SPINE_SAGITTAL_POINTS if spine and stack.orientation == "sagittal" else 0.0)


def _can_fuse(
    primary: tuple[SeriesRecord, StackRecord], other: tuple[SeriesRecord, StackRecord]
) -> bool:
    """MR stacks in the same coordinate system that cover a common region."""
    (ps, pk), (os, ok) = primary, other
    return (
        ps.modality == os.modality == "MR"
        and os.sequence not in _NOT_FOR_FUSION
        and ps.study_index == os.study_index
        and ps.frame_of_reference_index is not None
        and ps.frame_of_reference_index == os.frame_of_reference_index
        and _boxes_overlap(pk, ok)
    )


def _boxes_overlap(a: StackRecord, b: StackRecord) -> bool:
    (low_a, high_a), (low_b, high_b) = _box(a), _box(b)
    return bool(np.all(low_a < high_b) and np.all(low_b < high_a))


def _box(stack: StackRecord) -> tuple[np.ndarray, np.ndarray]:
    affine = np.array(stack.affine_lps)
    corners = np.array(list(np.ndindex(2, 2, 2))) * (np.array(stack.shape) - 1)
    points = corners @ affine[:3, :3].T + affine[:3, 3]
    return points.min(axis=0), points.max(axis=0)


def _nothing_usable(
    pairs: list[tuple[SeriesRecord, StackRecord]], rejected: list[Candidate], without_image: int
) -> TriageRecord:
    only_scale_missing = any(
        [g.check for g in k.gates if g.stops_pipeline] == ["scale_present"]
        and not s.localizer
        and not s.reformat
        for s, k in pairs
    )
    if only_scale_missing:
        reason = "The images have no scale, so a model would be tier B and not to scale; no stack was chosen."
    else:
        reason = "No series in this study can be turned into a 3D model."
    return TriageRecord(
        best_possible_tier=Tier.B if only_scale_missing else None,
        to_scale=not only_scale_missing,
        reason=reason,
        candidates=rejected,
        n_objects_without_image=without_image,
    )
