"""Stands in for the TotalSegmentator command. Behaviour is read from ``fake.json`` next to it."""

import json
import sys
from pathlib import Path

import nibabel as nib
import numpy as np

args = sys.argv[1:]
here = Path(__file__).parent
plan = json.loads((here / "fake.json").read_text())
with open(here / "calls.jsonl", "a") as f:
    f.write(json.dumps(args) + "\n")

flags = {"split": "--force_split", "roi_subset": "--roi_subset", "cpu": "cpu", "fast": "--fast"}
step = next((name for name, flag in reversed(flags.items()) if flag in args), "default")
if step in plan.get("oom", []):
    sys.exit("torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 GiB")
if step in plan.get("crash", []):
    sys.exit("ValueError: something else")

if plan.get("no_gpu"):
    print("No GPU detected. Running on CPU. This can be very slow.")

img = nib.load(args[args.index("-i") + 1])
labels = np.zeros(img.shape, dtype=np.uint8)
# Places are given on the grid of the scan; thick slices arrive with samples in between.
per_slice = img.shape[2] // plan["slices"] if "slices" in plan else 1
for label, (i, j, k) in plan["voxels"].items():
    labels[i, j, k * per_slice : (k + 1) * per_slice] = int(label)
boxes = plan.get("boxes", {})
boxes = boxes.get(args[args.index("--task") + 1], boxes)
for label, box in boxes.items():
    if label.isdigit():
        labels[tuple(slice(a, b) for a, b in zip(*box, strict=True))] = int(label)
affine = img.affine.copy()
if plan.get("shift_mm"):
    affine[0, 3] += plan["shift_mm"]
if plan.get("crop"):
    labels = labels[:-1]
nib.save(nib.Nifti1Image(labels, affine), args[args.index("-o") + 1])
