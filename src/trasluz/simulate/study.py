"""The slices of every series of a finished run, also of the series the model was not built from.

Series are named by neutral ids, ``v1``, ``v2`` … in the order of the run's own record. Nothing of a
header is passed on but the kind of image, its direction and its sizes.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np

from trasluz.core.hashing import sidecar_path, verify_sidecar
from trasluz.core.volume import Volume, load_nifti
from trasluz.ingest.records import StudyRecord

from .section import Plane, plane_of

_DIRECTIONS = ("sagittal", "coronal", "axial")


@dataclass(frozen=True)
class Series:
    """One stack of slices. ``axis`` is the one the slices were stacked along."""

    id: str
    modality: str
    sequence: str | None
    volume_path: Path
    axis: int
    thickness_mm: float | None
    #: Series with the same number share a frame of reference: their positions can be compared.
    frame: int | None
    #: The model was built from this one.
    source: bool

    @cached_property
    def volume(self) -> Volume:
        if sidecar_path(self.volume_path).exists():
            verify_sidecar(self.volume_path)
        return load_nifti(self.volume_path)

    @property
    def count(self) -> int:
        return self.volume.shape[self.axis]

    @cached_property
    def direction(self) -> str:
        normal = self.volume.affine[:3, self.axis]
        return _DIRECTIONS[int(np.abs(normal).argmax())]

    def plane(self, number: int) -> Plane:
        """Slice ``number``, from 1."""
        return plane_of(self.volume, self.axis, number - 1, self.thickness_mm)

    def heights(self, points: np.ndarray) -> np.ndarray:
        """At which slice, from 1 and with fractions, each point lies."""
        return self.volume.patient_to_index(points)[:, self.axis] + 1


def series_of(run_dir: str | Path, labels: Volume) -> list[Series]:
    """Every usable stack of the run whose place in the body can be compared with the model's."""
    root = Path(run_dir) / "ingest"
    record = StudyRecord.load(root / "study.json")
    found, home = [], None
    for series, stack in record.stacks():
        if not stack.usable or stack.volume_file is None or series.localizer:
            continue
        path = root / stack.volume_file
        if not path.is_file() or stack.affine_lps is None or stack.shape is None:
            continue
        same = stack.shape == labels.shape and np.allclose(stack.affine_lps, labels.affine, atol=1e-3)
        frame = (series.study_index, series.frame_of_reference_index)
        if same and home is None:
            home = frame
        axis = stack.slice_axis
        if axis is None:
            axis = int(np.argmax(np.linalg.norm(np.array(stack.affine_lps)[:3, :3], axis=0)))
        found.append((series, stack, path, axis, frame, same))
    out, source_seen = [], False
    for series, stack, path, axis, frame, same in found:
        # Without a shared frame of reference two series' positions mean different things.
        if home is not None and (frame != home or frame[1] is None) and not same:
            continue
        out.append(
            Series(
                id=f"v{len(out) + 1}", modality=series.modality, sequence=series.sequence,
                volume_path=path, axis=axis, thickness_mm=stack.slice_thickness_mm,
                frame=series.frame_of_reference_index, source=same and not source_seen,
            )
        )  # fmt: skip
        source_seen |= same
    return out
