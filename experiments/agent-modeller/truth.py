"""The thin labels, which nothing under test may read, and the distance to their surface."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "thick-slice"))
from common import boundary, slice_normal, surface_error
from compare import displayed

from trasluz.core.volume import Volume, load_nifti


class Truth:
    """Two surfaces per structure: the voxel boundary of the thin labels, and that boundary
    smoothed by the pipeline as it would show a thin scan. The second is the main reference:
    a smooth surface compared with a stepped one is charged for the steps."""

    def __init__(self, work: Path, study: str):
        self.labels: Volume = load_nifti(work / "truth" / f"{study}.nii.gz")
        self.normal = slice_normal(self.labels)
        self._smooth: dict[int, object] = {}

    def smooth(self, label: int):
        if not self._smooth:
            self._smooth = displayed(self.labels, [int(v) for v in np.unique(self.labels.data) if v])
        return self._smooth[label]

    def error(self, mesh, label: int) -> dict[str, float]:
        side = 1.5 * max(self.labels.spacing)
        a = surface_error(mesh, self.smooth(label), self.normal, side)
        b = surface_error(mesh, boundary(self.labels, label), self.normal, side)
        return {
            "mean": a["mean"], "p95": a["p95"], "max": a["max"],
            "mean_voxels": b["mean"], "p95_voxels": b["p95"],
        }  # fmt: skip
