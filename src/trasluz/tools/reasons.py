"""Why a stack was chosen, rejected or limited, in approved wording.

The records of ingest and triage hold sentences. They are written by code, but they travel through
files, so they are not repeated here: the reason is derived again from the technical fields and
said with a sentence from this file.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.gates import GATE_NAMES, GateResult, Outcome
from trasluz.core.structures import Tier
from trasluz.ingest import SeriesRecord, StackRecord, StudyRecord
from trasluz.triage.records import Candidate, TriageRecord
from trasluz.triage.rules import TIER_A_VOXEL_MM


class Reason(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    text: str = Field(description="Approved sentence for this code.")


_TEXT = {
    "voxels_small_enough": f"Every voxel side is within the {TIER_A_VOXEL_MM} mm limit of tier A.",
    "voxels_too_large": (
        f"The largest voxel side is above the {TIER_A_VOXEL_MM} mm limit of tier A, so the shape "
        "between slices is filled in."
    ),
    "scale_not_confirmed": "The scale of the images is not confirmed, so a model is tier B at best.",
    "localizer": "It is a planning view, not a volume.",
    "reformat": "It was computed from another series; the original slices are needed.",
    "not_ct_or_mr": "Only CT and MR series are used.",
    "no_geometry": "Its geometry is not known.",
    "several_people": "The input seems to hold images of more than one person. One person at a time.",
    "no_usable_series": "No series in this study can be turned into a 3D model.",
    "no_task": "The file does not say whether it is CT or MR. Give a task.",
    "pipeline_refused": "The pipeline refused this input.",
    "other_check": "A check without approved wording did not pass. The operator can see which one.",
}

#: Checks of gate 1 that can stop a stack or limit its detail.
CHECKS = {
    "nifti_readable": "The file cannot be read.",
    "one_volume": "The file does not hold one 3D volume within the size limit.",
    "affine_valid": "The position matrix of the file is not usable.",
    "position_present": "The position of the volume in the patient is missing or contradictory.",
    "values_finite": "Some voxels hold no number.",
    "image_position_present": "The images do not state their position in the patient.",
    "scale_present": "The size of the images in millimetres is unknown.",
    "not_a_localizer": "The images are marked as a planning view, not a volume.",
    "single_channel": "The images are in colour, so their values are not scanner intensities.",
    "one_frame_of_reference": "The slices do not share one coordinate system.",
    "matrix_size_uniform": "The slices do not all have the same number of rows and columns.",
    "volume_size_within_limit": "The volume is larger than the size limit.",
    "pixel_spacing_uniform": "The pixel spacing changes between slices.",
    "in_plane_axes_orthonormal": "The row and column directions are not at a right angle.",
    "orientation_uniform": "The slices do not all have the same orientation.",
    "enough_slices": "There are too few slices to form a volume.",
    "slice_positions_unique": "Several slices share a position.",
    "no_missing_slices": "Slices are missing.",
    "slice_spacing_uniform": "The slices are not evenly spaced.",
    "slice_step_along_normal": "The grid is not rectangular, as with a tilted gantry.",
    "pixels_decoded": "The pixel data could not be decoded.",
    "pixels_not_blank": "Every voxel has the same value.",
    "second_reader_geometry": "A second reader places this stack elsewhere.",
    "second_reader_pixels": "A second reader finds other voxel values.",
    "one_person": _TEXT["several_people"],
    "original_images": "The images are not the scanner's original slices, so detail may be lost.",
    "lossless_pixels": "The images were compressed with loss, so fine detail may have changed.",
    "scale_unit_stated": _TEXT["scale_not_confirmed"],
    "slices_contiguous": "Gaps or thick slices limit the detail along the slice axis.",
}


def reason(code: str) -> Reason:
    return Reason(code=code, text=_TEXT[code])


def _of_checks(gates: list[GateResult]) -> list[Reason]:
    found = [
        Reason(code=g.check, text=CHECKS[g.check]) if g.check in CHECKS else reason("other_check")
        for g in gates
    ]
    return list(dict.fromkeys(found))


def why(series: SeriesRecord, stack: StackRecord, candidate: Candidate) -> list[Reason]:
    """The reasons behind the role and the best tier of one stack."""
    if candidate.role == "rejected":
        if series.localizer:
            return [reason("localizer")]
        if series.reformat:
            return [reason("reformat")]
        if series.source == "dicom" and series.modality not in ("CT", "MR"):
            return [reason("not_ct_or_mr")]
        return _of_checks([g for g in stack.gates if g.stops_pipeline]) or [reason("no_geometry")]
    if candidate.best_tier is Tier.A:
        return [reason("voxels_small_enough")]
    if not candidate.to_scale:
        return [reason("scale_not_confirmed")]
    caps = [g for g in stack.gates if g.outcome is Outcome.WARN and g.values.get("caps_tier")]
    large = (stack.largest_voxel_side_mm or 0.0) > TIER_A_VOXEL_MM
    return ([reason("voxels_too_large")] if large else []) + _of_checks(caps)


def why_none(study: StudyRecord, choice: TriageRecord) -> list[Reason]:
    """Why no stack was chosen, and what is wrong with the stacks there are."""
    if choice.primary is not None:
        return []
    stopped = _of_checks([g for g in study.study_gates if g.stops_pipeline])
    if stopped:
        return stopped
    per_stack = [r for c in choice.candidates for r in why(*study.stack(c.stack_id), c)]
    return [reason("no_usable_series"), *dict.fromkeys(per_stack)]


_GATE_STOP = {
    1: "The geometry of the images did not pass.",
    2: "Left and right could not be trusted. A person must check the orientation of the scan.",
}


def stopped_by(gates: list[GateResult]) -> list[Reason]:
    """One reason per gate that stopped the study."""
    numbers = sorted({g.gate for g in gates if g.stops_pipeline})
    return [
        Reason(
            code=f"gate_{n}",
            text=_GATE_STOP.get(n, f"The check '{GATE_NAMES[n]}' did not pass.")
            + " Nothing was corrected and no 3D model was made.",
        )
        for n in numbers
    ]
