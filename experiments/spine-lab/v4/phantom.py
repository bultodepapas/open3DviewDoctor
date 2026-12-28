"""Compare passes under a known translation. Generate signal from voxels, not the mesh projector."""

import sys
from pathlib import Path

import numpy as np
from refine import constraints, deform, dump
from retention import HELD_OUT, dice, load_mask, pieces, slices_last, thicken
from scipy import ndimage as nd
from surface import iso

from trasluz.mesh.surface import TriangleMesh
from trasluz.mesh.voxelise import revoxelise


def views(truth, rng):
    output = []
    slabs = {}
    for axis, key in enumerate(["source", "cross", "fit1"]):
        vol = slices_last(truth, axis)
        step = round(4 / vol.spacing[2])
        thickness = step * vol.spacing[2]
        data = vol.data.astype("f")
        # Centre the box even for an even number of samples.
        x = np.arange(-step, step + 1)
        weights = np.clip(step / 2 + 0.5 - abs(x), 0, 1)
        smooth = nd.convolve1d(data, weights / weights.sum(), axis=2, mode="constant")
        smooth = nd.gaussian_filter(smooth, [0.35 / vol.spacing[0], 0.35 / vol.spacing[1], 0])
        view = thicken(vol.with_data(smooth), step, axis % step)
        noisy = (view.data * (-1 if axis == 2 else 1) + rng.normal(0, 0.025, view.shape)).astype(
            "f"
        )
        output.append((key, view.with_data(noisy), np.eye(4)))
        slabs[key] = {"thickness_mm": thickness}
    return output, slabs


def run(root, out):
    rng = np.random.default_rng(4091)
    records = []
    for case in HELD_OUT[:3]:
        scan = load_mask(root, case, "t2_SPACE")
        for label, truth in pieces(slices_last(scan, int(np.abs(scan.direction[0]).argmax()))):
            surface = nd.gaussian_filter(truth.data.astype("f"), 0.55 / np.array(truth.spacing))
            target = iso(surface - 0.5, truth, np.zeros(3))
            delta = np.array([0.45, -0.4, 0.35]) * rng.choice([-1, 1], size=3)
            original = TriangleMesh(target.points + delta, target.triangles)
            images, slabs = views(truth, rng)
            models = {"initial": original, "unshifted": target}
            for mode, limits in [("plane", [0.24]), ("gauss", [0.24]), ("box", [0.24, 0.15, 0.09])]:
                m = {"vertebrae_test": original}
                for index, limit in enumerate(limits, 1):
                    rows, _ = constraints(m, images, slabs, mode)
                    m, _ = deform(
                        m,
                        rows,
                        {"grid": 3.0, "spring": 0.18, "tether": 0.16, "limit": limit},
                        mode="strict",
                    )
                    models[mode + str(index)] = m["vertebrae_test"]
            values = {tag: dice(revoxelise(m, truth), truth.data) for tag, m in models.items()}
            records.append({"case": case, "label": label, "delta": delta.tolist(), "dice": values})
            print(case, label, values, flush=True)
    dump(
        out / "phantom.json",
        {
            "pieces": records,
            "mean": {
                k: float(np.mean([r["dice"][k] for r in records])) for k in records[0]["dice"]
            },
        },
    )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
