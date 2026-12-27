"""The model's own probabilities on its 1.5 mm grid, which the pipeline throws away.

    gpu-run <seg env>/bin/python -I soft.py <task> <image.nii.gz> <out.npz> [<image> <out> ...]

Runs in the segmentation environment. For each class: the margin of its probability over the best
other class of the same model part (float16, -1..1), cropped to where it is above -0.98.
``affine`` is the RAS affine of the 1.5 mm grid.
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

import nibabel as nib
import numpy as np
from totalsegmentator import nnunet
from totalsegmentator.map_to_binary import class_map
from totalsegmentator.python_api import totalsegmentator

KEPT = {}
_predict = nnunet.nnUNetv2_predict


def predict(dir_in, dir_out, task_id, *args, **kwargs):
    with tempfile.TemporaryDirectory(dir=str(dir_out)) as tmp:
        path = Path(tmp) / "p.npz"
        kwargs["save_probabilities_path"] = path
        kwargs["use_cropped_logits_resampling"] = False
        _predict(dir_in, dir_out, task_id, *args, **kwargs)
        p = np.load(path)["probabilities"]  # (class, z, y, x)
    grid = nib.load(Path(dir_in) / "s01_0000.nii.gz")
    KEPT[task_id] = (p.transpose(0, 3, 2, 1), grid.affine)


nnunet.nnUNetv2_predict = predict


def names_of(task: str, task_id: int, classes: int) -> dict[int, int]:
    """Class of the model part to label of the task."""
    import totalsegmentator.map_to_binary as m
    from totalsegmentator import registry  # noqa: F401 - fails early on another version

    if task not in ("total", "total_mr"):
        return {n: n for n in range(1, classes)}
    parts = m.class_map_5_parts if task == "total" else m.class_map_parts_mr
    part = (m.map_taskid_to_partname_ct if task == "total" else m.map_taskid_to_partname_mr)[task_id]
    label = {v: k for k, v in class_map[task].items()}
    return {n: label[name] for n, name in parts[part].items() if name in label}


def main() -> None:
    task, rest = sys.argv[1], sys.argv[2:]
    for image, out in zip(rest[::2], rest[1::2], strict=True):
        KEPT.clear()
        start = time.perf_counter()
        seg = totalsegmentator(image, None, ml=True, task=task, quiet=True)
        found = {"labels_native": np.asanyarray(seg.dataobj).astype(np.uint8)}
        for task_id, (p, affine) in KEPT.items():
            found["affine"], found["shape"] = affine, np.array(p.shape[1:])
            for n, label in names_of(task, task_id, len(p)).items():
                if (p[n] > 0.5).sum() < 5:
                    continue
                margin = p[n] - np.delete(p, n, axis=0).max(axis=0)
                near = np.argwhere(margin > -0.98)
                lo, hi = near.min(axis=0), near.max(axis=0) + 1
                box = tuple(slice(a, b) for a, b in zip(lo, hi, strict=True))
                found[f"m{label}"], found[f"lo{label}"] = margin[box].astype(np.float16), lo
        np.savez_compressed(out, **found)
        print(out, len([k for k in found if k[0] == "m"]), round(time.perf_counter() - start, 1), flush=True)


if __name__ == "__main__":

    main()
