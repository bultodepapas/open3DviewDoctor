"""Stands in for the TotalSpineSeg command. Behaviour is read from ``spine.json`` next to it."""

import json
import sys
from pathlib import Path

import nibabel as nib
import numpy as np

args = sys.argv[1:]
here = Path(__file__).parent
plan = json.loads((here / "spine.json").read_text())
with open(here / "spine-calls.jsonl", "a") as f:
    f.write(json.dumps(args) + "\n")
if plan.get("crash"):
    sys.exit(f"ValueError: step 1 failed on {args[0]}")

# Boxes in patient millimetres (RAS, as in the file), on a 1 mm grid around the image.
img = nib.load(args[0])
index = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)]) * (np.array(img.shape) - 1)
corners = index @ img.affine[:3, :3].T + img.affine[:3, 3]
low = np.floor(corners.min(axis=0)) - 1
size = np.ceil(corners.max(axis=0) - low).astype(int) + 2
labels = np.zeros(size, dtype=np.uint8)
for label, (a, b) in plan["boxes"].items():
    start, stop = (np.round(np.array(x) - low).astype(int) for x in (a, b))
    labels[tuple(slice(max(0, p), max(0, q)) for p, q in zip(start, stop, strict=True))] = int(label)
affine = np.eye(4)
affine[:3, 3] = low
out = Path(args[1]) / "step2_output"
out.mkdir(parents=True)
nib.save(nib.Nifti1Image(labels, affine), out / "input.nii.gz")
