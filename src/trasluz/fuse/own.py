"""What the spine model itself drew between the slices of the scan.

That model works on an even grid of 1 mm. Its labels are read at the slices of the scan, and what it
drew between them would be lost. Here it says how the shape goes on from one slice to the next, for
the vertebrae and discs that no other series of the study helps with.

It is the model's reading of the same thick slices, not a measurement, and the record of the filling
says so (``StructureFill.model_between``). It was compared with the plain fill on public scans, with a
truth and with the images of a series that neither had seen: experiments/thick-slice/README.md.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from trasluz.core.hashing import verify_sidecar
from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume, load_nifti
from trasluz.prepare import SideView, filled_grid

from .view import side_view

#: Not the canal and the cord, which gained in some studies and lost in others, nor the sacrum,
#: which could be compared in one study only.
SHAPED = ("vertebrae_", "intervertebral_disc_")


def model_between(
    folder: Path, said: dict | None, labels: Volume, table: StructureTable, spacing_mm: float
) -> tuple[SideView | None, list[int]]:
    """The model's own map on the grid the gaps are filled in on, and the labels it may shape.

    ``folder`` and ``said``: the output and the provenance of the segmentation stage. (None, [])
    when the spine model had no part in it.
    """
    from trasluz.segment.spine import OFFSET  # imported late: needs the lab's settings

    record = (said or {}).get("spine_model") or {}
    name = record.get("labels_on_its_own_grid")
    if not record.get("used") or not name or not (folder / name).is_file():
        return None, []
    present = {int(v) for v in np.unique(labels.data)}
    wanted = [
        s.label
        for s in table.structures
        if s.label > OFFSET and s.label in present and s.key.startswith(SHAPED)
    ]
    if not wanted:
        return None, []
    verify_sidecar(folder / name)
    fine = load_nifti(folder / name)
    numbered = fine.data.astype(np.int32) + OFFSET
    kept = np.where(np.isin(numbered, wanted), numbered, 0).astype(labels.data.dtype)
    return side_view(fine.with_data(kept), None, np.eye(4), filled_grid(labels, spacing_mm)), wanted


__all__ = ["SHAPED", "model_between"]
