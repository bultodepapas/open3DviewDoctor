"""Register secondary series. Keep the witness images out of reconstruction."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import load_nifti
from trasluz.fuse.register import register


def roi(labels, image):
    return (
        ndi.affine_transform(
            (labels.data != 0).astype(np.uint8),
            np.linalg.inv(labels.affine) @ image.affine,
            output_shape=image.shape,
            order=0,
        )
        > 0
    )


def align(folder, witnesses):
    main = load_nifti(folder / "source.nii.gz")
    labels = load_nifti(folder / "native.nii.gz")
    mask = roi(labels, main)
    if mask.sum() < 500:
        raise ValueError("Invalid native grid or insufficient overlap")
    record = {}
    for name in ["cross", *witnesses]:
        image = load_nifti(folder / f"{name}.nii.gz")
        # Use the smaller field as fixed so registration sees tissue in both views.
        reverse = min(np.array(image.spacing) * image.shape) < (
            min(np.array(main.spacing) * main.shape) * 0.65
        )
        try:
            result = (
                register(image, main, roi(labels, image))
                if reverse
                else register(main, image, mask)
            )
            matrix = np.linalg.inv(result.matrix) if reverse else result.matrix
            record[name] = {
                "accepted": result.accepted,
                "reason": result.reason,
                "matrix": matrix.tolist(),
                "shift_mm": result.shift_mm,
                "disagreement_mm": result.disagreement_mm,
                "turn_deg": result.turn_deg,
            }
        except (RuntimeError, ValueError) as exc:
            record[name] = {"accepted": False, "reason": type(exc).__name__}
        print(name, {k: v for k, v in record[name].items() if k != "matrix"}, flush=True)
    hashes = {p.name: sha256_file(p) for p in sorted(folder.glob("*.nii.gz"))}
    (folder / "registration.json").write_text(
        json.dumps({"inputs": hashes, "series": record}, indent=2, allow_nan=False)
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("witnesses", nargs="+")
    args = p.parse_args()
    align(args.folder, args.witnesses)
