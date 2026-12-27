"""One label map per torso from the TotalSegmentator small subset (one mask per structure there).

    python torso.py <Totalsegmentator_dataset_small_v201.zip> <out folder>

Takes the first COUNT subjects, in the order of their names, that hold every structure of NEEDED.
Writes ``<subject>.nii.gz`` with the structures of KEPT, for reach.py, and ``<subject>-all.nii.gz``
with every structure, for the run time.
"""

from __future__ import annotations

import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np

from trasluz.core.volume import load_nifti, save_nifti

COUNT = 8
KEPT = {
    1: "aorta", 2: "inferior_vena_cava", 3: "portal_vein_and_splenic_vein",
    4: "iliac_artery_left", 5: "iliac_artery_right", 6: "iliac_vena_left", 7: "iliac_vena_right",
    8: "kidney_left", 9: "kidney_right", 10: "rib_left_8", 11: "rib_right_8", 12: "rib_left_11",
    13: "rib_right_11", 14: "hip_left", 15: "hip_right", 16: "colon",
}  # fmt: skip
NEEDED = (
    "aorta",
    "portal_vein_and_splenic_vein",
    "iliac_artery_left",
    "kidney_left",
    "rib_left_8",
    "hip_left",
)
CLASS = {
    "aorta": "large vessel", "inferior_vena_cava": "large vessel",
    "portal_vein_and_splenic_vein": "narrow vessel", "iliac_artery": "narrow vessel",
    "iliac_vena": "narrow vessel", "kidney": "kidney", "rib": "rib", "hip": "hip bone", "colon": "colon",
}  # fmt: skip


def torso_class(label: int) -> str:
    return next(c for name, c in CLASS.items() if KEPT[label].startswith(name))


def main() -> None:
    source, out = zipfile.ZipFile(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    files = [n for n in source.namelist() if "/segmentations/" in n and n.endswith(".nii.gz")]
    subjects = sorted({n.split("/segmentations/")[0] for n in files})
    done = 0
    for subject in subjects:
        masks = {
            Path(n).name.removesuffix(".nii.gz"): n for n in files if n.startswith(subject + "/")
        }
        with tempfile.TemporaryDirectory() as tmp:

            def read(name, tmp=tmp, masks=masks):
                path = Path(tmp) / "mask.nii.gz"
                path.write_bytes(source.read(masks[name]))
                return load_nifti(path)

            if not all(read(n).data.any() for n in NEEDED):
                continue
            first = read(NEEDED[0])
            kept = np.zeros(first.shape, dtype=np.uint8)
            for label, name in KEPT.items():
                kept[read(name).data > 0] = label
            every = np.zeros(first.shape, dtype=np.uint8)
            for label, name in enumerate(sorted(masks), start=1):
                every[read(name).data > 0] = label
        name = Path(subject).name
        save_nifti(first.with_data(kept), out / f"{name}.nii.gz")
        save_nifti(first.with_data(every), out / f"{name}-all.nii.gz")
        print(name, first.shape, np.round(first.spacing, 2), len(np.unique(every)) - 1, flush=True)
        done += 1
        if done == COUNT:
            break


if __name__ == "__main__":
    main()
