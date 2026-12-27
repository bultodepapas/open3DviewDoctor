"""Gate 1: can these slices form one volume, and with which affine?

Everything is computed from ImagePositionPatient and ImageOrientationPatient. SliceThickness is
only compared with the result; SpacingBetweenSlices is not read at all. Nothing is corrected.
"""

from __future__ import annotations

from typing import Literal

import numpy as np

from ..core.gates import GateResult, Outcome, Value
from . import memory
from . import tolerances as tol
from .discover import DEFAULT_LIMITS, Limits
from .frames import Frame
from .stacks import Stack, lateral_offsets, orientation_difference_deg, volume_tags


def result(
    check: str, kind: Literal["hard", "soft"], outcome: Outcome, message: str, **values: Value
) -> GateResult:
    return GateResult(
        gate=1, check=check, kind=kind, outcome=outcome, message=message, values=values
    )


def hard(check: str, ok: bool, good: str, bad: str, **values: Value) -> GateResult:
    return result(
        check, "hard", Outcome.PASS if ok else Outcome.FAIL, good if ok else bad, **values
    )


def stopped(gates: list[GateResult]) -> bool:
    return any(g.stops_pipeline for g in gates)


def tier_cap(gates: list[GateResult]) -> str | None:
    """``B`` when any warning says the detail is limited, whatever the voxel size."""
    return "B" if any(g.values.get("caps_tier") == "B" for g in gates) else None


def check_stack(
    stack: Stack, limits: Limits = DEFAULT_LIMITS, *, second_reader: bool = True
) -> list[GateResult]:
    """The header checks, in order. Checks that need a passed one before them are left out.

    ``second_reader`` says whether a second copy of the volume will be held for comparison.
    """
    gates = _presence(stack)
    gates += _source_quality(stack)
    if not stack.has_geometry or stopped(gates):
        return gates
    gates += _in_plane(stack, limits, second_reader)
    gates += _along_normal(stack)
    if not stopped(gates):
        gates.append(_thickness(stack))
    return gates


def _presence(stack: Stack) -> list[GateResult]:
    images, frames = stack.images, stack.frames
    n_localizer = sum(i.localizer for i in images)
    thin_planning_view = any(i.localizer_hint for i in images) and len(frames) < tol.FEW_SLICES
    n_computed = sum(f.computed for f in frames) or sum(i.reformat for i in images)
    n_scaled = sum(f.pixel_spacing is not None for f in frames)
    colour = max(i.samples for i in images)
    frames_of_reference = len({i.frame_of_reference for i in images})
    return [
        hard(
            "image_position_present",
            stack.has_geometry,
            "Every slice states its position and orientation in the patient.",
            "The images do not state their position and orientation in the patient, so they cannot be stacked.",
            n_slices=len(frames),
        ),
        hard(
            "scale_present",
            n_scaled == len(frames),
            "Every slice states its pixel spacing.",
            "The pixel spacing is missing, so the size of the images in millimetres is unknown.",
            n_slices_with_spacing=n_scaled,
            n_slices=len(frames),
        ),
        hard(
            "header_agrees_with_itself",
            not any(f.contradictory for f in frames),
            "No image states its position, size or rescale twice with different values.",
            "Some images state their position, pixel size or rescale in two places with different "
            "values, and nothing says which one is right. A person must look at the files.",
            n_slices=sum(f.contradictory for f in frames),
        ),
        hard(
            "not_a_localizer",
            n_localizer == 0 and not thin_planning_view,
            "The images are not marked as a localizer.",
            "The images are marked as a localizer, a planning view and not a volume."
            if n_localizer
            else f"The series is described as a planning view and has only {len(frames)} slices "
            "in this direction, so it is not used as a volume.",
        ),
        hard(
            "not_computed_images",
            n_computed == 0,
            "The images are not marked as computed from others.",
            "The images are marked as computed from other images, such as a projection, a "
            "reformat or a map; the original slices are needed.",
        ),
        hard(
            "not_fluoroscopy",
            not any(i.fluoroscopy for i in images),
            "The images are not marked as fluoroscopy.",
            "The images are marked as fluoroscopy: repeated pictures of a few slices, not a volume.",
        ),
        hard(
            "not_a_mosaic",
            not any(i.mosaic for i in images),
            "Each image is one slice.",
            f"Each of the {len(frames)} images is a mosaic: a whole volume laid out as tiles in one "
            "picture. This form is not read. An export as single slices or as a multi-frame file "
            "is needed.",
        ),
        hard(
            "single_channel",
            colour == 1,
            "The images have one intensity channel.",
            "The images are in colour, so their values are not scanner intensities.",
            channels=colour,
        ),
        hard(
            "one_frame_of_reference",
            frames_of_reference == 1,
            "All slices share one coordinate system.",
            f"The {len(frames)} slices name {frames_of_reference} different coordinate systems "
            "(DICOM frames of reference), so their positions cannot be compared. A person who knows "
            "how the files were exported must look at them.",
            n_frames_of_reference=frames_of_reference,
            n_slices=len(frames),
        ),
    ]


def _source_quality(stack: Stack) -> list[GateResult]:
    images = stack.images
    captured = any(i.secondary_capture for i in images)
    # A reformat may still call itself ORIGINAL: some scanners compute it before they send it.
    derived = any(i.derived or i.reformat for i in images) or any(f.computed for f in stack.frames)
    lossy = any(i.lossy for i in images)
    out = []
    if not all(i.original for i in images) and not (captured or derived):
        out.append(
            result(
                "original_images",
                "soft",
                Outcome.WARN,
                "The images do not say that they are the scanner's original slices.",
                caps_tier="B",
            )
        )
    elif captured or derived:
        what = "secondary captures" if captured else "derived images"
        out.append(
            result(
                "original_images",
                "soft",
                Outcome.WARN,
                f"The images are {what}, not the scanner's original slices, so detail may have been lost.",
                secondary_capture=captured,
                derived=derived,
                reformat=any(i.reformat for i in images),
                caps_tier="B",
            )
        )
    else:
        out.append(
            result(
                "original_images",
                "soft",
                Outcome.PASS,
                "The images are the scanner's original slices.",
            )
        )
    if lossy:
        out.append(
            result(
                "lossless_pixels",
                "soft",
                Outcome.WARN,
                "The images were compressed with loss, so fine detail and exact values may have changed.",
                caps_tier="B",
            )
        )
    else:
        out.append(
            result("lossless_pixels", "soft", Outcome.PASS, "No lossy compression is recorded.")
        )
    if any(i.localizer_hint for i in images):
        out.append(
            result(
                "localizer_by_description",
                "soft",
                Outcome.WARN,
                "The series is described as a planning view, although the images are not marked as one.",
            )
        )
    if any(i.reformat_hint and not i.reformat for i in images):
        out.append(
            result(
                "possibly_computed",
                "soft",
                Outcome.WARN,
                "The series is described as computed from other images, although the images are "
                "not marked as such.",
                caps_tier="B",
            )
        )
    elif any(i.map_hint for i in images):
        out.append(
            result(
                "possibly_computed",
                "soft",
                Outcome.WARN,
                "The images are marked as original and as a map of computed values at once, so "
                "their values may not be plain image brightness.",
            )
        )
    n_inverted = sum(i.inverted for i in images)
    if n_inverted == len(images):
        out.append(
            result(
                "intensity_direction",
                "soft",
                Outcome.WARN,
                "The images ask to be displayed with inverted brightness; the stored values were "
                "kept, so bright and dark may be exchanged.",
            )
        )
    elif n_inverted:
        out.append(
            hard(
                "intensity_direction",
                False,
                "",
                "Some images ask to be displayed with inverted brightness and others do not, so "
                "their values cannot be compared.",
                n_inverted=n_inverted,
                n_images=len(images),
            )
        )
    return out


def _in_plane(stack: Stack, limits: Limits, second_reader: bool) -> list[GateResult]:
    frames = stack.frames
    sizes = {(f.rows, f.cols) for f in frames}
    spacings = np.array([f.pixel_spacing for f in frames])
    extent = max(max(f.rows, f.cols) for f in frames)
    scale_drift = float(np.max(np.ptp(spacings, axis=0)) * extent)
    axes_error = max(_axes_error(f) for f in frames)
    angle = max(orientation_difference_deg(frames[0], f) for f in frames)
    return [
        hard(
            "matrix_size_uniform",
            len(sizes) == 1,
            "All slices have the same number of rows and columns.",
            "The slices do not all have the same number of rows and columns.",
            n_sizes=len(sizes),
        ),
        volume_size(stack, limits, second_reader),
        hard(
            "pixel_spacing_uniform",
            scale_drift <= tol.IN_PLANE_SCALE_MM,
            "All slices have the same pixel spacing.",
            "The pixel spacing changes between slices.",
            drift_over_image_mm=round(scale_drift, 4),
            tolerance_mm=tol.IN_PLANE_SCALE_MM,
        ),
        hard(
            "in_plane_axes_orthonormal",
            axes_error <= tol.AXES,
            "The row and column directions are unit vectors at a right angle.",
            "The row and column directions are not unit vectors at a right angle.",
            largest_error=round(axes_error, 7),
            tolerance=tol.AXES,
        ),
        hard(
            "orientation_uniform",
            angle <= tol.ORIENTATION_DEG,
            "All slices have the same orientation.",
            "The slices do not all have the same orientation.",
            largest_angle_deg=round(angle, 5),
            tolerance_deg=tol.ORIENTATION_DEG,
        ),
    ]


def volume_size(stack: Stack, limits: Limits, second_reader: bool) -> GateResult:
    """The fixed limit, and the memory of this machine at this moment."""
    voxels = sum(f.rows * f.cols for f in stack.frames)
    needed = memory.bytes_needed(stack.frames, second_reader=second_reader)
    allowed = memory.bytes_allowed(limits)
    values: dict[str, Value] = {
        "voxels": voxels,
        "limit": limits.max_voxels,
        "needed_gib": round(needed / memory.GIB, 2),
    }
    if voxels <= limits.max_voxels and allowed is not None and needed > allowed:
        # The figure for this machine is stated only when it decides: it changes from run to run.
        return out_of_memory(needed, allowed, **values)
    return hard(
        "volume_size_within_limit",
        voxels <= limits.max_voxels,
        "The volume is within the size limit.",
        "The volume is larger than the size limit.",
        **values,
    )


def out_of_memory(needed: int, allowed: int, **values: Value) -> GateResult:
    return hard(
        "volume_size_within_limit",
        False,
        "",
        f"Reading this volume needs about {needed / memory.GIB:.1f} GiB of memory, and "
        f"{allowed / memory.GIB:.1f} GiB can be used on this machine now. It was not read.",
        **{**values, "needed_gib": round(needed / memory.GIB, 2)},
        allowed_gib=round(allowed / memory.GIB, 2),
    )


def _axes_error(f: Frame) -> float:
    return max(
        abs(float(np.linalg.norm(f.row_dir)) - 1),
        abs(float(np.linalg.norm(f.col_dir)) - 1),
        abs(float(np.dot(f.row_dir, f.col_dir))),
    )


def _along_normal(stack: Stack) -> list[GateResult]:
    frames = stack.frames
    n = len(frames)
    gates = [
        hard(
            "enough_slices",
            n >= tol.MIN_SLICES,
            "There are enough slices to form a volume.",
            "There are too few slices to form a volume.",
            n_slices=n,
            minimum=tol.MIN_SLICES,
        )
    ]
    if n < 2:
        return gates
    if tol.MIN_SLICES <= n < tol.FEW_SLICES:
        gates.append(
            result(
                "slab_depth",
                "soft",
                Outcome.WARN,
                "The stack is a thin slab of few slices, so structures may extend beyond it.",
                n_slices=n,
                limit=tol.FEW_SLICES,
            )
        )
    p = stack.positions @ stack.normal
    steps = np.diff(p)
    n_repeated = int(np.sum(steps <= tol.SAME_POSITION_MM))
    most = int(np.bincount(np.cumsum(np.r_[0, steps > tol.SAME_POSITION_MM])).max())
    mixed = volume_tags(frames)
    if mixed:
        gates.append(
            hard(
                "one_volume_per_stack",
                False,
                "",
                "The slices belong to several volumes that differ in how they were recorded, such "
                "as the echo or the diffusion weighting, and they could not be separated.",
                differ_in=mixed,
            )
        )
    gates.append(
        hard(
            "slice_positions_unique",
            n_repeated == 0,
            "No two slices share a position.",
            f"Several slices share a position, up to {most} at the same place, and nothing that was "
            "read from the headers separates them into single volumes.",
            n_repeated=n_repeated,
            most_at_one_position=most,
            tolerance_mm=tol.SAME_POSITION_MM,
        )
    )
    real = steps[steps > tol.SAME_POSITION_MM]
    if len(real) == 0:
        return gates
    usual = float(np.percentile(real, 25, method="lower"))  # missing slices only lengthen intervals
    missing = int(sum(round(s / usual) - 1 for s in real if s / usual >= tol.MISSING_SLICE_RATIO))
    gates.append(
        hard(
            "no_missing_slices",
            missing == 0,
            "No slice is missing between the first and the last.",
            "The distance between some slices is a multiple of the usual one, so slices are missing.",
            n_missing=missing,
            usual_interval_mm=round(usual, 4),
            largest_interval_mm=round(float(real.max()), 4),
        )
    )
    mean = float((p[-1] - p[0]) / (n - 1))
    off_grid = float(np.max(np.abs(p - np.linspace(p[0], p[-1], n))))
    limit = min(tol.POSITION_MM, max(tol.ROUNDED_POSITION_MM, tol.SPACING_FRACTION * mean))
    gates.append(
        hard(
            "slice_spacing_uniform",
            off_grid <= limit + 1e-6,
            "The slices are evenly spaced.",
            "The slices are not evenly spaced.",
            spacing_mm=round(mean, 5),
            largest_offset_from_grid_mm=round(off_grid, 5),
            tolerance_mm=round(limit, 5),
        )
    )
    gates.append(_tilt(stack, float(p[-1] - p[0])))
    return gates


def _tilt(stack: Stack, depth: float) -> GateResult:
    """A tilted gantry shifts each slice sideways: the grid is sheared.

    This stops the stack. A sheared affine could describe it, but not what comes after: a NIfTI
    quaternion, SimpleITK and the segmentation models assume perpendicular axes and drop the
    shear without a message. Untilting means resampling, which must be an explicit, recorded step.
    """
    lateral = np.linalg.norm(lateral_offsets(stack.frames), axis=1)
    drift = float(lateral.max())
    angle = float(np.degrees(np.arctan2(lateral[-1], abs(depth)))) if depth else 0.0
    return hard(
        "slice_step_along_normal",
        drift <= tol.POSITION_MM,
        "The slices are stacked straight, perpendicular to their plane.",
        "Each slice is shifted sideways from the one before, as with a tilted gantry, so the grid is not rectangular.",
        largest_sideways_shift_mm=round(drift, 5),
        tilt_deg=round(angle, 4),
        tolerance_mm=tol.POSITION_MM,
    )


def slice_spacing(stack: Stack) -> float:
    p = stack.positions @ stack.normal
    return float((p[-1] - p[0]) / (len(p) - 1))


def slice_thickness(stack: Stack) -> float | None:
    values = [f.thickness for f in stack.frames if f.thickness]
    return max(values) if values else None


def _thickness(stack: Stack) -> GateResult:
    check = "slices_contiguous"
    spacing, thickness = slice_spacing(stack), slice_thickness(stack)
    if thickness is None:
        return result(
            check,
            "soft",
            Outcome.NOT_RUN,
            "The slice thickness is not stated.",
            spacing_mm=round(spacing, 4),
        )
    values: dict[str, Value] = {
        "spacing_mm": round(spacing, 4),
        "thickness_mm": round(thickness, 4),
    }
    if spacing - thickness > tol.GAP_FRACTION * thickness:
        message = "There are gaps between the slices that were not imaged."
    elif thickness > tol.TIER_A_VOXEL_MM + 0.005 >= spacing:
        message = "The slices overlap and are thicker than their spacing, so detail along the slice axis is limited."
    else:
        return result(
            check, "soft", Outcome.PASS, "The slices cover the volume without gaps.", **values
        )
    return result(check, "soft", Outcome.WARN, message, **values, caps_tier="B")


def affine_from_positions(stack: Stack) -> np.ndarray:
    """Index (column, row, slice) to LPS millimetres of the voxel centre."""
    first, last = stack.frames[0], stack.frames[-1]
    between_rows, between_cols = first.pixel_spacing  # type: ignore[misc]
    affine = np.eye(4)
    affine[:3, 0] = first.row_dir * between_cols
    affine[:3, 1] = first.col_dir * between_rows
    affine[:3, 2] = (last.position - first.position) / (len(stack.frames) - 1)
    affine[:3, 3] = first.position
    return affine
