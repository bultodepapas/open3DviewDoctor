"""Segmentation: runs a specialist model as a subprocess, one job at a time.

    from trasluz.segment import segment
    result = segment("volume.nii.gz", "out/", task="total_mr")

Writes the canonical label map on the grid of the input, the structure table and a
provenance record. The model lives in its own environment and is never imported.
"""

from .settings import SegmentationError, Settings, UsageStatsEnabled
from .totalseg import (
    GridMismatch,
    LicenceRequired,
    SegmentationResult,
    WeightsMissing,
    download_weights,
    segment,
)

__all__ = [
    "GridMismatch",
    "LicenceRequired",
    "SegmentationError",
    "SegmentationResult",
    "Settings",
    "UsageStatsEnabled",
    "WeightsMissing",
    "download_weights",
    "segment",
]
