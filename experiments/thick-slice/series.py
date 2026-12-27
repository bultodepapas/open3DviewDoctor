"""Thick series in three planes, simulated from a thin public scan, and what the model makes of them.

    python series.py <spider folder> <out folder> --cases 142 162 209 [--segment]

Per case: ``sag``, ``cor`` and ``ax`` (slices 4.5 mm apart, 4 mm thick, pixels 0.6 mm), each
with ``image.nii.gz`` and, with --segment, ``labels.nii.gz`` from the pipeline's segmentation stage;
``t2`` and ``t1`` are the real thick series of the same patient. ``truth.nii.gz`` is the mask on the
thin grid. The coronal and axial series are taken after the patient "moved" by the rigid motion
in ``motion.json``, as people do between series; their affines do not know about it.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from common import load_mha
from scipy import ndimage

from trasluz.core.volume import Volume, load_nifti, save_nifti

SPACING, THICKNESS, PIXEL = 4.5, 4.0, 0.6
HELD_OUT = (5, 7, 11, 18, 22, 34, 35, 41, 45, 50)
DEV = (142, 162, 209, 220, 234, 239, 241)


def rigid(degrees, mm, centre) -> np.ndarray:
    """LPS to LPS: a turn about ``centre`` followed by a shift."""
    rx, ry, rz = np.deg2rad(degrees)
    cx, sx, cy, sy, cz, sz = np.cos(rx), np.sin(rx), np.cos(ry), np.sin(ry), np.cos(rz), np.sin(rz)
    turn = (
        np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
        @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
        @ np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    )
    out = np.eye(4)
    out[:3, :3] = turn
    out[:3, 3] = np.asarray(centre) - turn @ centre + mm
    return out


def motion_of(case: int, plane: str, centre) -> np.ndarray:
    """A made-up movement between series, repeatable: up to about 2 mm and 1.5 degrees."""
    if plane == "sag":
        return np.eye(4)
    rng = np.random.default_rng([case, {"cor": 1, "ax": 2}[plane]])
    return rigid(rng.uniform(-1.5, 1.5, 3), rng.uniform(-2, 2, 3), centre)


def grid_of(thin: Volume, plane: str) -> tuple[tuple[int, int, int], np.ndarray]:
    """Shape and affine of a thick series; its slices are stacked along one axis of the thin grid."""
    lps = [int(np.argmax(np.abs(thin.direction[a]))) for a in range(3)]  # thin axis nearest L, P, S
    axis = {"sag": lps[0], "cor": lps[1], "ax": lps[2]}[plane]
    rows, cols = (a for a in range(3) if a != axis)
    order, size = (rows, cols, axis), (PIXEL, PIXEL, SPACING)
    extent = [thin.shape[a] * thin.spacing[a] for a in order]
    shape = tuple(int(e / s) for e, s in zip(extent, size, strict=True))
    affine = np.eye(4)
    affine[:3, :3] = thin.direction[:, order] * size
    corner = thin.index_to_patient([-0.5] * 3)
    left = [(e - n * s) / 2 for e, n, s in zip(extent, shape, size, strict=True)]
    affine[:3, 3] = corner + thin.direction[:, order] @ (np.array(left) + np.array(size) / 2)
    return shape, affine


def sample(volume: Volume, shape, affine, motion, order: int, offsets=(0.0,)) -> np.ndarray:
    """``volume`` at the voxels of a grid, averaged over positions across the slice (mm)."""
    normal = affine[:3, 2] / np.linalg.norm(affine[:3, 2])
    ijk = np.stack(np.meshgrid(*map(np.arange, shape), indexing="ij"), axis=-1).reshape(-1, 3)
    at = ijk @ affine[:3, :3].T + affine[:3, 3]
    total = np.zeros(len(at), dtype=np.float32)
    for mm in offsets:
        p = (at + mm * normal) @ motion[:3, :3].T + motion[:3, 3]
        q = volume.patient_to_index(p)
        total += ndimage.map_coordinates(volume.data, q.T, order=order, mode="nearest", output=np.float32)
    return (total / len(offsets)).reshape(shape)


def thick(thin: Volume, plane: str, motion) -> Volume:
    shape, affine = grid_of(thin, plane)
    across = np.linspace(-THICKNESS / 2, THICKNESS / 2, 8, endpoint=False) + THICKNESS / 16
    image = thin.with_data(thin.data.astype(np.float32))
    data = sample(image, shape, affine, motion, 1, across)
    return Volume(np.rint(data).astype(np.int16), affine)


def make(root: Path, out: Path, case: int) -> None:
    folder = root / f"case-{case}"
    thin = load_mha(folder / "images" / f"{case}_t2_SPACE.mha")
    truth = load_mha(folder / "masks" / f"{case}_t2_SPACE.mha")
    here = out / str(case)
    here.mkdir(parents=True, exist_ok=True)
    save_nifti(truth.with_data(truth.data.astype(np.uint8)), here / "truth.nii.gz")
    save_nifti(thin.with_data(thin.data.astype(np.int16)), here / "thin.nii.gz")
    centre, motions = thin.index_to_patient(np.array(thin.shape) / 2), {}
    for plane in ("sag", "cor", "ax"):
        motion = motion_of(case, plane, centre)
        motions[plane] = motion.tolist()
        (here / plane).mkdir(exist_ok=True)
        save_nifti(thick(thin, plane, motion), here / plane / "image.nii.gz")
    for name in ("t2", "t1"):
        path = folder / "images" / f"{case}_{name}.mha"
        if path.exists():
            (here / name).mkdir(exist_ok=True)
            real = load_mha(path)
            save_nifti(real.with_data(np.rint(real.data).astype(np.int16)), here / name / "image.nii.gz")
    (here / "motion.json").write_text(json.dumps(motions))


def run_model(folder: Path) -> None:
    from trasluz.segment import segment

    if (folder / "labels.nii.gz").exists():
        return
    done = segment(folder / "image.nii.gz", folder / "model", "total_mr", allow_preview=False)
    save_nifti(done.label_map, folder / "labels.nii.gz")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--cases", type=int, nargs="+", default=list(DEV))
    p.add_argument("--segment", action="store_true")
    a = p.parse_args()
    for case in a.cases:
        if not (a.out / str(case) / "motion.json").exists():
            make(a.root, a.out, case)
        if a.segment:
            for image in sorted((a.out / str(case)).glob("*/image.nii.gz")):
                run_model(image.parent)
        print(case, load_nifti(a.out / str(case) / "truth.nii.gz").shape, flush=True)


if __name__ == "__main__":
    main()
