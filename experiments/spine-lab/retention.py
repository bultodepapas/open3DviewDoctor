"""Synthetic resampling loss on SPIDER masks. This does not compare full pipelines."""

import json
import sys
from pathlib import Path

import numpy as np
from scipy.ndimage import find_objects
from surface import build_field, iso

from trasluz.core.volume import Volume
from trasluz.mesh.voxelise import revoxelise
from trasluz.prepare import interpolate_labels

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "thick-slice"))
from common import HELD_OUT, dice, load_mask, on_grid, slices_last, thicken


def pieces(scan):
    """Two largest vertebral labels clear of all six faces. Crop each with 8 mm padding."""
    counts = np.bincount(scan.data.ravel())
    bounds = find_objects(scan.data, max_label=99)
    interior = [
        i
        for i, box in enumerate(bounds, 1)
        if box and all(0 < s.start and s.stop < n for s, n in zip(box, scan.shape, strict=True))
    ]
    if len(interior) < 2:
        raise ValueError("Fewer than two interior vertebral labels")
    pad = np.ceil(8 / np.array(scan.spacing)).astype(int)
    for label in sorted(interior, key=lambda i: -int(counts[i]))[:2]:
        box = bounds[label - 1]
        lo = np.maximum([s.start for s in box] - pad, 0)
        hi = np.minimum([s.stop for s in box] + pad, scan.shape)
        affine = scan.affine.copy()
        affine[:3, 3] = scan.index_to_patient(lo)
        yield label, Volume(scan.data[tuple(map(slice, lo, hi))] == label, affine)


def measure(labels, truth):
    field, start, _ = build_field(labels, None, np.eye(4), 1, sigma=0.8, weight=0)
    predicted = revoxelise(iso(field, labels, start, passes=2), truth)
    error = np.count_nonzero(predicted ^ truth.data) * truth.voxel_volume_mm3
    return {"dice": dice(predicted, truth.data), "symmetric_error_mm3": float(error)}


def mean(rows):
    return {k: float(np.mean([r[k] for r in rows])) for k in rows[0]}


def compare(truth):
    # Keep the same origin and directions when sampling the ideal 1 mm labels.
    affine = truth.affine.copy()
    affine[:3, :3] = truth.direction
    shape = np.ceil((np.array(truth.shape) - 1) * truth.spacing).astype(int) + 1
    grid = Volume(np.zeros(shape, np.uint8), affine)
    native = grid.with_data(on_grid(truth, grid).astype(np.uint8))
    # Average over every possible starting slice of the 4 mm stack.
    phases = [
        measure(interpolate_labels(thicken(native, 4, p), target_spacing_mm=1).volume, truth)
        for p in range(4)
    ]
    return {"direct": measure(native, truth), "indirect": mean(phases), "phases": phases}


def run(root):
    rows = []
    for case in HELD_OUT[:3]:
        scan = load_mask(root, case, "t2_SPACE")
        sagittal = slices_last(scan, int(np.abs(scan.direction[0]).argmax()))
        for label, truth in pieces(sagittal):
            rows.append({"case": case, "label": label, **compare(truth)})
    return {
        "scope": "SPIDER t2_SPACE masks, synthetic resampling only, no image segmentation.",
        "direct": "Nearest to 1 mm isotropic, sigma 0.8 mm, two relaxation passes.",
        "indirect": "Same labels every 4 mm sagittal, interpolated, same extraction. Mean of phases 0-3.",
        "mean": {m: mean([r[m] for r in rows]) for m in ("direct", "indirect")},
        "pieces": rows,
    }


if __name__ == "__main__":
    root, out = map(Path, sys.argv[1:])
    report = run(root)
    out.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps(report["mean"], indent=2))
