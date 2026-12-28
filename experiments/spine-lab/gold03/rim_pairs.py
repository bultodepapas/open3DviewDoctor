"""Compare alternatives on the same native pixels, including a fixed exterior band."""

import sys
from pathlib import Path
from statistics import fmean

import numpy as np
from outlines import METHODS
from scipy import ndimage as nd

# isort: split
from recheck import split_score
from reference import DISCS, document, load_views, put, sealed, surfaces
from rescan import SERIES, previous

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mrscan"))
from slabs import lattice, slabs


def candidates(out, k, old):
    rec = document(out / (k + "-trials.json"))
    if rec["prior"] != sealed(out / "prior.npz"):
        raise ValueError("Wrong parent")
    models = {"prior": old}
    for t, row in rec["models"].items():
        p = out / (k + "-" + t + ".npz")
        if sealed(p) != row["digest"]:
            raise ValueError("Changed trial")
        models[t] = surfaces(p)[k]
    if set(models) != set(METHODS):
        raise ValueError("Incomplete trial")
    return models


def observations(image, weights, pitch):
    # Independent fixed inner and distant samples. Exclude the scored strip from both.
    solid = weights["prior"] >= 0.5
    if not solid.any() or solid.all():
        return
    d = nd.distance_transform_edt(~solid, pitch) - nd.distance_transform_edt(solid, pitch)

    def context(mask):
        blur = lambda a: nd.gaussian_filter(a.astype(float), 2.15 / pitch, mode="constant")
        w = blur(mask)
        return blur(image * mask) / np.maximum(w, 1e-7), w > 0.025

    dark, a = context((d < -1) & (d >= -2.7))
    light, b = context((d > 3.1) & (d < 5.5))
    use = a & b & (d >= -1) & (d <= 3.1) & ((light - dark) > 0.045)
    if use.sum() < 30:
        return
    # Signed assumption only for sectors with a darker interior and brighter surround.
    return {
        "count": int(use.sum()),
        "mae": {
            k: float(np.abs((light + w * (dark - light) - image)[use]).mean())
            for k, w in weights.items()
        },
    }


def band(data, boxes, pitch):
    old = boxes["prior"]
    pad = np.r_[np.ceil(6.0 / pitch).astype(int), 0]
    lo = np.maximum(0, old["start"] - pad)
    hi = np.minimum(data.shape, old["start"] + old["0"].shape + pad)
    crop = data[tuple(map(slice, lo, hi))]
    weights = {}
    for k, b in boxes.items():
        weight = np.zeros(crop.shape, "f")
        if b:
            start = b["start"] - lo
            a = np.maximum(start, 0)
            end = np.minimum(crop.shape, start + b["0"].shape)
            if (end > a).all():
                weight[tuple(map(slice, a, end))] = (
                    b["0"][tuple(map(slice, a - start, end - start))] / 65535.0
                )
        weights[k] = weight
    rows = {}
    for i in range(crop.shape[2]):
        rec = observations(crop[:, :, i], {t: w[:, :, i] for t, w in weights.items()}, pitch)
        if rec:
            rows[str(i + 1 + lo[2])] = rec
    if rows:
        return {
            "slices": rows,
            "mean": {t: fmean(r["mae"][t] for r in rows.values()) for t in boxes},
        }


def evaluate(out, volumes):
    prior = previous(out)
    views = load_views(out, volumes, SERIES)
    poses = {
        c["series"]: np.array(c["matrix"])
        for c in document(out / "guide.json")["cards"]
        if c["slice"] == 1
    }
    for k in reversed(DISCS):
        models = candidates(out, k, prior[k])
        edge = out / ("edges-" + k + ".json")
        if not edge.exists():
            put(edge, [split_score(models, views, a) for a in (False, True)])
        blocks = {t: lattice(m, "disc") for t, m in models.items()}
        rows = {}
        for name, (view, reg) in views.items():
            data = view.image.data
            boxes = {
                t: slabs(aff, f[:1], poses[name], data.shape, view.thickness)
                for t, (aff, f) in blocks.items()
            }
            if not boxes["prior"]:
                continue
            r = band(
                data / max(np.percentile(data[::4, ::4, :], 99), 1e-7),
                boxes,
                np.array(view.image.spacing[:2]),
            )
            if r:
                rows[name] = r
        result = {
            "edges": sealed(edge),
            "trials": sealed(out / (k + "-trials.json")),
            "series": rows,
        }
        put(out / ("band-" + k + ".json"), result)
        print(
            k,
            {
                n: [
                    round(1000 * (r["mean"]["prior"] - r["mean"][t]), 3)
                    for t in models
                    if t != "prior"
                ]
                for n, r in rows.items()
            },
            flush=True,
        )


if __name__ == "__main__":
    evaluate(*map(Path, sys.argv[1:]))
