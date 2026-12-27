"""The link between a filled-in label map and the scan.

Gate 5 compares a mesh with the label map it was made from. When that map was filled in, gate 5
alone would only show that the mesh agrees with our own filling. This check closes the gap: on
every slice of the scan the filled map must hold exactly the outlines the scan gave.
"""

from __future__ import annotations

import numpy as np

from trasluz.core.gates import GateResult, Outcome
from trasluz.core.volume import Volume

from .holdout import USUAL_REACH
from .records import Interpolated


def check_measured_slices(labels: Volume, filled: Interpolated) -> GateResult:
    """Hard gate: same box, same outlines on the measured slices, no label added or lost."""
    record, volume = filled.record, filled.volume
    corners = [[-0.5] * 3, *(np.diag(labels.shape) - 0.5), np.array(labels.shape) - 0.5]
    new_corners = [[-0.5] * 3, *(np.diag(volume.shape) - 0.5), np.array(volume.shape) - 0.5]
    off = labels.index_to_patient(corners) - volume.index_to_patient(new_corners)
    box_mm = float(np.linalg.norm(off, axis=1).max())
    planes = record.measured_output_slices
    changed = -1
    if (
        len(planes) == labels.shape[record.slice_axis]
        and max(planes) < volume.shape[record.slice_axis]
    ):
        kept = np.take(volume.data, planes, axis=record.slice_axis)
        if kept.shape == labels.data.shape:
            changed = int(np.count_nonzero(kept != labels.data))
    same_labels = np.array_equal(np.unique(labels.data), np.unique(volume.data))
    ok = changed == 0 and box_mm <= 1e-3 and same_labels
    return GateResult(
        gate=5,
        check="measured_slices_unchanged",
        kind="hard",
        outcome=Outcome.PASS if ok else Outcome.FAIL,
        message="On every slice of the scan the filled-in label map equals the original one."
        if ok
        else "Filling in between slices changed what was measured on the slices.",
        values={
            "measured_slices": len(planes),
            "changed_voxels": changed,
            "box_difference_mm": box_mm,
            # Which structures, and the errors behind the choice, are in ``interpolation.json``.
            "structures_tested_by_hiding_slices": sum(
                f.hold_out is not None and bool(f.hold_out.error_mm) for f in record.structures
            ),
            "structures_with_a_longer_reach": sum(
                (f.reach_intervals or 0) > USUAL_REACH for f in record.structures
            ),
        },
    )
