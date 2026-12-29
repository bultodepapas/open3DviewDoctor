"""Compare thickness-weighted added coverage with adjacent signal on native slices."""

import sys
from pathlib import Path

import numpy as np
from local05 import SERIES, document, load_views, put, sealed, surfaces
from scipy.ndimage import distance_transform_edt

# isort: split

from refine04 import local_views

from trasluz.mesh.voxelise import revoxelise


def coverage(m, im, thickness):
    layers = []
    for h in (-1 / 3, 0.0, 1 / 3):
        a = im.affine.copy()
        a[:3, 3] += h * thickness * a[:3, 2] / im.spacing[2]
        layers.append(revoxelise(m, type(im)(np.zeros(im.shape, bool), a)))
    return np.mean(layers, axis=0)


def contrast(image, old, new, pitch, scale):
    extra = new - old
    inside = extra > 0.5
    if inside.sum() < 30:
        return None
    d = distance_transform_edt(~inside, sampling=pitch)
    outside = (new == 0) & (old == 0) & (d > 0.7) & (d <= 2.5)
    if outside.sum() < 30 or scale <= 0:
        return None
    difference = (float(np.median(image[outside])) - float(np.median(image[inside]))) / scale
    return {"samples": int(inside.sum()), "ring": int(outside.sum()), "contrast": difference}


def compare(views, old, proposals):
    result = {k: {} for k in proposals}
    for s, (im, t) in zip(views, local_views(views), strict=True):
        a = coverage(old, im, t)
        scale = float(np.percentile(im.data, 99))
        for k, m in proposals.items():
            b = coverage(m, im, t)
            rows = []
            for i in range(im.shape[2]):
                row = contrast(im.data[:, :, i], a[:, :, i], b[:, :, i], im.spacing[:2], scale)
                if row:
                    rows.append(dict(slice=i + 1, **row))
            result[k][s] = rows
            print(
                k,
                s,
                [(r["slice"], r["samples"], round(r["contrast"], 3)) for r in rows],
                flush=True,
            )
    return result


def choose(scores):
    # Require corroborating local contrast over multiple slices in both views.
    eligible = []
    for k, series in scores.items():
        values = []
        for s in ("cross", "source", "t1"):
            records = series.get(s, [])
            if len({r["slice"] for r in records}) != len(records):
                break
            rows = [r["contrast"] for r in records]
            if not np.isfinite(rows).all():
                break
            if len(rows) < 2 or sum(v > 0.025 for v in rows) < 2 or np.median(rows) <= 0.025:
                break
            values.append(np.median(rows))
        else:
            eligible.append((np.mean(values), k))
    return max(eligible)[1] if eligible else None


def run(root, volumes, out):
    finish = document(out / "finish.json")
    meta = document(out / "inputs.json")
    if (
        finish["meshes"] != sealed(out / "candidates.npz")
        or meta["staged"] != sealed(out / "proposal.npz")
        or any(meta["volumes"][s] != sealed(volumes / (s + ".nii.gz")) for s in SERIES)
    ):
        raise ValueError("Changed inputs")
    views = load_views(root, volumes, SERIES)
    rows = compare(views, surfaces(out / "proposal.npz")["base"], surfaces(out / "candidates.npz"))
    put(
        out / "scores.json",
        {"finish": sealed(out / "finish.json"), "scores": rows, "choice": choose(rows)},
    )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
