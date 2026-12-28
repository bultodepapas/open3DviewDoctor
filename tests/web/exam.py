"""An exam of the direction phantom with several series, as a scanner would leave it: DICOM files,
thick slices, two planes, one series tilted, one without a stated thickness and one whose
coordinates are its own. And an AI version of its model whose surface was moved in known places."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.append(str(Path(__file__).parents[1] / "ingest"))

from synthetic_dicom import CORONAL, SAGITTAL, Slices, Tags, turned, write_classic

from trasluz.core.volume import save_nifti
from trasluz.ingest import ingest_study
from trasluz.phantoms.generate import Item, Phantom, render
from trasluz.phantoms.shapes import Box, BoxUnion
from trasluz.run import run_study

#: As ``chiral_block``, in patient LPS mm.
ITEMS = [
    Item("block", BoxUnion((Box((0.0, 0.0, 0.0), (40.0, 30.0, 24.0)),
                            Box((-14.0, -10.0, 16.0), (12.0, 10.0, 8.0)))), 100.0),
    Item("marker_right", Box((-32.0, 0.0, 0.0), (8.0, 8.0, 8.8)), 200.0, side="right"),
    Item("marker_anterior", Box((0.0, -28.0, 0.0), (12.0, 10.0, 8.8)), 300.0),
    Item("marker_superior", Box((0.0, 0.0, 34.0), (10.0, 10.0, 13.2)), 400.0),
]  # fmt: skip
TILT_DEG = 10.0
#: Thickness and distance between slices, mm. They differ on purpose.
SAGITTAL_MM, TILTED_MM, CORONAL_STEP_MM = (4.0, 5.0), (3.0, 4.0), 6.0


def _series(axes, step: float, n: int, middle, pixel=1.0, size=100, thickness=None) -> Slices:
    right, down = np.array(axes[0]), np.array(axes[1])
    normal = np.cross(right, down)
    affine = np.eye(4)
    affine[:3, :3] = np.column_stack([right * pixel, down * pixel, normal * step])
    affine[:3, 3] = np.array(middle) - affine[:3, :3] @ ((np.array([size, size, n]) - 1) / 2)
    drawn = render("series", ITEMS, (size, size, n), affine)
    positions = [affine[:3, 3] + k * step * normal for k in range(n)]
    pixels = np.rint(drawn.image.data).astype(np.int16).transpose(2, 1, 0)
    return Slices(pixels, positions, axes, (pixel, pixel), thickness or step)


def build_exam(folder: Path):
    """The result of the real chain. The model is made from the sagittal series."""
    study, one = folder / "study", {"study_uid": "1.2.3.4", "frame_of_reference": "1.2.3.5"}
    write_classic(_series(SAGITTAL, SAGITTAL_MM[1], 17, (0, 0, 8), thickness=SAGITTAL_MM[0]),
                  study / "a", Tags(series_uid="1.2.3.6", **one))  # fmt: skip
    # Tilted, and only around the block: the upper marker lies outside.
    write_classic(_series(turned(TILT_DEG), TILTED_MM[1], 9, (0, 0, 0), thickness=TILTED_MM[0]),
                  study / "b", Tags(series_uid="1.2.3.7", series_number=2, **one))  # fmt: skip
    write_classic(_series(CORONAL, CORONAL_STEP_MM, 13, (0, 0, 8)), study / "c",
                  Tags(series_uid="1.2.3.8", series_number=3, extra={"SliceThickness": None}, **one))  # fmt: skip
    write_classic(_series(CORONAL, 6.0, 13, (0, 0, 8)), study / "d",
                  Tags(series_uid="1.2.3.9", series_number=4, study_uid="1.2.3.4",
                       frame_of_reference="1.2.3.99"))  # fmt: skip
    record = ingest_study(study, folder / "first")
    chosen = next(k for s, k in record.stacks() if k.orientation == "sagittal")
    phantom: Phantom = render("labels", ITEMS, chosen.shape, np.array(chosen.affine_lps))
    save_nifti(phantom.labels, folder / "labels.nii.gz")
    phantom.table.save(folder / "structures.json")
    result = run_study(study, folder / "run", labels_path=folder / "labels.nii.gz",
                       table_path=folder / "structures.json", stack_id=chosen.stack_id)  # fmt: skip
    (folder / "run" / "segment").mkdir(exist_ok=True)
    for name in ("labels.nii.gz", "structures.json"):
        (folder / "run" / "segment" / name).write_bytes((folder / name).read_bytes())
    return result


#: One corner of the block's surface on its left face and one on its back, moved straight out, in mm.
BUMPS = (((1, 0, 0), 3.0), ((0, 1, 0), 1.5))


def bumped(mesh):
    """The same surface with two spikes, and where their tips are. The corner that is moved is the one
    nearest to the middle of the face, so the face around it is flat and the height is the distance."""
    points = mesh.points.copy()
    tips = []
    for normal, height in BUMPS:
        out = np.array(normal, dtype=float)
        face = np.array([0.0, 0.0, 0.0]) + out * (mesh.points @ out).max()
        n = int(np.argmin(np.linalg.norm(mesh.points - face, axis=1)))
        points[n] += height * out
        tips.append((points[n].copy(), height))
    return type(mesh)(points, mesh.triangles), tips
