"""Two public scans with a truth finer than the model's grid, in the folder layout of series.py.

    python fine_truth.py <public data folder> <out folder>
    python fine_truth.py <folder with more specimens of lumbarsr> <out folder> 02 05 12

``knee``: MRI, 0.35 mm voxels, bones drawn by a specialist (kneebones3dify). ``bone08``: clinical CT
of a dry vertebra, averaged to 0.53 x 0.53 x 1.05 mm; its truth is the micro-CT of the same bone at
0.105 mm (lumbarsr).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import nibabel as nib
import numpy as np
import series
import SimpleITK as sitk
from matplotlib.image import imread
from scipy import ndimage

from trasluz.core.coords import LPS_RAS
from trasluz.core.volume import Volume, save_nifti


def knee(public: Path) -> tuple[Volume, Volume]:
    root = public / "kneebones3dify"
    reader = sitk.ImageSeriesReader()
    reader.SetFileNames(reader.GetGDCMSeriesFileNames(str(root / "Data")))
    image = reader.Execute()
    affine = np.eye(4)
    affine[:3, :3] = np.reshape(image.GetDirection(), (3, 3)) * np.array(image.GetSpacing())
    affine[:3, 3] = image.GetOrigin()
    masks = np.stack([imread(p) for p in sorted((root / "GT-Masks").glob("*.png"))])
    # The masks run against the slices: in this order the bones' edges lie on the image's edges.
    inside = masks.transpose(2, 1, 0)[:, :, ::-1] > 0
    parts, n = ndimage.label(inside)
    sizes = np.bincount(parts.ravel(), minlength=n + 1)
    out = np.zeros(inside.shape, np.uint8)
    for value, part in enumerate(np.argsort(sizes[1:])[::-1][:3] + 1, start=1):
        out[parts == part] = value
    data = sitk.GetArrayFromImage(image).transpose(2, 1, 0)
    return Volume(data, affine), Volume(out, affine)


def bone(folder: Path, number: str) -> tuple[Volume, Volume]:
    scan = nib.load(next(folder.rglob(f"Lumbar{number}_ClinicalCT_195X_195Y_500Z_B_registered.nii.gz")))
    mask = nib.load(next(folder.rglob(f"Lumbar{number}_MicroPCCT_105um_BoneMask.nii.gz")))
    data = np.asanyarray(mask.dataobj)
    data = data[tuple(slice(0, n // 2 * 2) for n in data.shape)] > 0
    affine = LPS_RAS @ mask.affine
    # Every second voxel is enough: 0.21 mm.
    half = affine.copy()
    half[:3, :3] *= 2
    half[:3, 3] = (affine @ [0.5, 0.5, 0.5, 1])[:3]
    small = data.reshape(data.shape[0] // 2, 2, data.shape[1] // 2, 2, -1, 2).mean((1, 3, 5)) > 0.5
    size = (5, 5, 10)
    shape = [n // s for n, s in zip(scan.shape, size)]
    ct = np.asanyarray(scan.dataobj)[: shape[0] * 5, : shape[1] * 5, : shape[2] * 10].astype(np.float32)
    ct = ct.reshape(shape[0], 5, shape[1], 5, shape[2], 10).mean((1, 3, 5))
    rng = np.random.default_rng(0)  # averaging removed the scanner's noise; put a usual amount back
    ct += rng.normal(0, 20, ct.shape)
    big = affine.copy()
    big[:3, :3] *= size
    big[:3, 3] = (affine @ [2, 2, 4.5, 1])[:3]
    return Volume(ct, big), Volume(small.astype(np.uint8), half)


def save_bone(folder: Path, out: Path, number: str) -> None:
    image, truth = bone(folder, number)
    here = out / f"bone{number}"
    (here / "iso").mkdir(parents=True, exist_ok=True)
    save_nifti(image.with_data(np.rint(image.data).astype(np.int16)), here / "iso" / "image.nii.gz")
    save_nifti(truth, here / "truth.nii.gz")


def main() -> None:
    public, out = Path(sys.argv[1]), Path(sys.argv[2])
    if len(sys.argv) > 3:  # more specimens of lumbarsr, from the folder given first
        for number in sys.argv[3:]:
            save_bone(public, out, number)
        return
    image, truth = knee(public)
    here = out / "knee"
    here.mkdir(parents=True, exist_ok=True)
    save_nifti(image, here / "thin.nii.gz")
    save_nifti(truth, here / "truth.nii.gz")
    series.SPACING, series.THICKNESS, series.PIXEL = 4.0, 3.5, 0.4
    centre, motions = image.index_to_patient(np.array(image.shape) / 2), {}
    for plane in ("sag", "cor", "ax"):
        motion = series.motion_of(0, plane, centre)
        motions[plane] = motion.tolist()
        (here / plane).mkdir(exist_ok=True)
        save_nifti(series.thick(image, plane, motion), here / plane / "image.nii.gz")
    (here / "iso").mkdir(exist_ok=True)
    save_nifti(image, here / "iso" / "image.nii.gz")
    (here / "motion.json").write_text(json.dumps(motions))
    save_bone(public / "lumbarsr", out, "08")


if __name__ == "__main__":
    main()
