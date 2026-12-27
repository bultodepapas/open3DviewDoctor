"""Optional stage between segmentation and meshing: fill in label maps between thick slices.

Only the outlines on the measured slices are used. Those slices keep their labels exactly;
everything between them is filled in, and the record says how much. The result stays tier B.
"""

from .check import check_measured_slices
from .holdout import choice_settings
from .interpolate import (
    METHODS,
    MIN_RATIO,
    filled_grid,
    interpolate_files,
    interpolate_labels,
    needs_filling,
    slice_axis_of,
)
from .records import HoldOut, Interpolated, InterpolationRecord, SideView, StructureFill
from .refine import RefineRecord, can_refine, left_as_drawn, refine_files, refine_labels

__all__ = [
    "METHODS",
    "MIN_RATIO",
    "HoldOut",
    "Interpolated",
    "InterpolationRecord",
    "RefineRecord",
    "SideView",
    "StructureFill",
    "can_refine",
    "check_measured_slices",
    "choice_settings",
    "filled_grid",
    "interpolate_files",
    "interpolate_labels",
    "left_as_drawn",
    "needs_filling",
    "refine_files",
    "refine_labels",
    "slice_axis_of",
]
