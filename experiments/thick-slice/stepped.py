"""Muscles that a model draws differently from one thick slice to the next: data for the test.

    python stepped.py make <folder with MyoSegmenTUM raw/> <out> --cases 01 02 ...
    python stepped.py segment <out> --cases 01 ... [--variants base cubic iso mirror shift]   (GPU)

MyoSegmenTUM spine [8]: axial water images (pixels 1.02 mm, slices 4 mm) of 54 people, with the back
muscles (erector spinae) and the psoas outlined by hand between the upper edge of L2 and the lower edge
of L5. A sagittal series of 17 slices, 5 mm apart and 4.5 mm thick, pixels 1 mm, is cut from it.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import SimpleITK as sitk
from scipy import ndimage

from trasluz.core.volume import Volume, load_nifti, save_nifti

SPACING, THICKNESS, PIXEL, SLICES = 5.0, 4.5, 1.0, 17
PARTS = {"erector_spinae_left": 1, "erector_spinae_right": 2, "psoas_left": 3, "psoas_right": 4}


def read(raw: Path, case: str) -> tuple[Volume, Volume]:
    """The water image and the masks. The image file has no geometry that SimpleITK reads; that of
    the fat image of the same acquisition holds."""
    fat = sitk.ReadImage(str(raw / case / "muscle/FAT.dcm"))
    affine = np.eye(4)
    affine[:3, :3] = np.array(fat.GetDirection()).reshape(3, 3) * fat.GetSpacing()
    affine[:3, 3] = fat.GetOrigin()
    water = sitk.GetArrayFromImage(sitk.ReadImage(str(raw / case / "muscle/WATER.dcm"))).transpose(2, 1, 0)
    truth = np.zeros(water.shape, np.uint8)
    for name, value in PARTS.items():
        mask = sitk.ReadImage(str(raw / case / f"muscle/{name}_{case}.mha"))
        truth[sitk.GetArrayFromImage(mask).transpose(2, 1, 0) > 0] = value
    return Volume(water.astype(np.float32), affine), Volume(truth, affine)


def sagittal(water: Volume, truth: Volume) -> Volume:
    at = truth.index_to_patient(np.argwhere(truth.data > 0))
    middle = [np.median(at[np.isin(truth.data[truth.data > 0], side)][:, 0]) for side in ((1, 3), (2, 4))]
    ends = water.index_to_patient(np.array([[-0.5] * 3, np.array(water.shape) - 0.5]))
    low, high = ends.min(0), ends.max(0)
    size = [int((high[a] - low[a]) / PIXEL) for a in (1, 2)]
    affine = np.zeros((4, 4))
    affine[1, 0], affine[2, 1], affine[0, 2], affine[3, 3] = PIXEL, PIXEL, SPACING, 1
    affine[:3, 3] = [np.mean(middle) - (SLICES - 1) / 2 * SPACING, low[1] + PIXEL / 2, low[2] + PIXEL / 2]
    ijk = np.stack(np.meshgrid(np.arange(size[0]), np.arange(size[1]), np.arange(SLICES), indexing="ij"), -1)
    p = ijk.reshape(-1, 3) @ affine[:3, :3].T + affine[:3, 3]
    total = np.zeros(len(p), np.float32)
    across = (np.arange(6) + 0.5) / 6 * THICKNESS - THICKNESS / 2
    for mm in across:
        q = water.patient_to_index(p + [mm, 0, 0])
        total += ndimage.map_coordinates(water.data, q.T, order=1, mode="nearest", output=np.float32)
    return Volume(np.rint(total / len(across)).reshape(ijk.shape[:3]).astype(np.int16), affine)



def variant(image: Volume, name: str) -> Volume:
    """The same images in another position for the model's own grid."""
    if name == "base":
        return image
    if name == "mirror":  # left becomes right; left and right change places in the labels too (``across.py``)
        axis = int(np.argmax(np.abs(image.affine[0, :3])))
        return image.with_data(np.flip(image.data, axis).copy())
    if name == "shift":  # half a voxel of the model along every axis
        data = ndimage.shift(image.data.astype(np.float32), [0.75 / s for s in image.spacing], order=1, mode="nearest")
        return image.with_data(np.rint(data).astype(np.int16))
    if name == "cubic":  # slices put in between before the model sees the images
        axis = int(np.argmax(image.spacing))
        n = int(np.ceil(image.spacing[axis] / 1.5 - 1e-6)) // 2 * 2 + 1
        fine = ndimage.zoom(image.data.astype(np.float32), [n if a == axis else 1 for a in range(3)], order=3,
                            mode="nearest", grid_mode=True)
        affine = image.affine.copy()
        first = np.zeros(3)
        first[axis] = -(n // 2) / n
        affine[:3, 3] = image.index_to_patient(first)
        affine[:3, axis] /= n
        return Volume(np.rint(np.maximum(fine, 0)).astype(np.int16), affine)
    if name == "iso":  # the model's own grid of 1.5 mm, with the same middle as the images
        size = np.array(image.shape) * image.spacing
        shape = np.maximum(np.ceil(size / 1.5 - 1e-3).astype(int), 1)
        at = [((np.arange(n) - (n - 1) / 2) * 1.5 / s + (m - 1) / 2) for n, m, s in zip(shape, image.shape, image.spacing)]
        fine = image.data.astype(np.float32)
        for axis, where in enumerate(at):  # one axis after another is the same as all at once
            shape_now = [len(where) if a == axis else k for a, k in enumerate(fine.shape)]
            matrix, offset = np.ones(3), np.zeros(3)
            matrix[axis], offset[axis] = 1.5 / image.spacing[axis], where[0]
            fine = ndimage.affine_transform(fine, matrix, offset, tuple(shape_now), order=3, mode="nearest")
        affine = image.affine.copy()
        affine[:3, :3] = image.affine[:3, :3] / image.spacing * 1.5
        affine[:3, 3] = image.index_to_patient(np.array([w[0] for w in at]))
        return Volume(np.rint(np.maximum(fine, 0)).astype(np.int16), affine)
    raise ValueError(name)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=("make", "segment"))
    p.add_argument("folders", type=Path, nargs="+")
    p.add_argument("--cases", nargs="+", required=True)
    p.add_argument("--variants", nargs="+", default=["base"])
    a = p.parse_args()
    out = a.folders[-1]
    for case in a.cases:
        here = out / case
        if a.what == "make":
            here.mkdir(parents=True, exist_ok=True)
            water, truth = read(a.folders[0], case)
            save_nifti(truth, here / "truth.nii.gz")
            save_nifti(sagittal(water, truth), here / "image.nii.gz")
            continue
        from trasluz.segment import segment

        for name in a.variants:
            if (here / name / "provenance.json").exists():
                continue
            save_nifti(variant(load_nifti(here / "image.nii.gz"), name), here / f"{name}.nii.gz")
            segment(here / f"{name}.nii.gz", here / name, "total_mr", spine="off", allow_preview=False)
            print(case, name, flush=True)


if __name__ == "__main__":
    main()
