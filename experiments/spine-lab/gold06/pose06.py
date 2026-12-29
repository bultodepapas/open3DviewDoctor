"""Test whether a small translation can change image agreement in different regions.
Use native plane intersections only. Never move an image or apply the trial to a mesh.
"""

import sys
from pathlib import Path

import numpy as np
from evidence06 import document, put, registered, sealed, surfaces
from scipy.ndimage import map_coordinates


def corr(a, b):
    a = a - a.mean()
    b = b - b.mean()
    return float((a @ b) / max(np.linalg.norm(a) * np.linalg.norm(b), 1e-8))


def intersections(view, cross, centre):
    # For a sagittal row and slice, solve for the column in each coronal plane.
    x, y, _, pitch = view[:4]
    b, z = cross[:2]
    m = np.linalg.inv(y)
    ref = z @ m
    if abs(ref[2, 0]) < 0.02:
        raise ValueError("Nearly parallel slices")
    target = np.r_[centre, 1.0]
    r = y @ target
    s = z @ target
    cols = np.arange(x.shape[2])
    rows = np.arange(x.shape[1])
    planes = np.arange(b.shape[2])
    i, j, k = np.meshgrid(
        cols[abs(cols - r[2]) * pitch[2] < 16],
        rows[abs(rows - r[1]) * pitch[1] < 13],
        planes[abs(planes - s[2]) * cross[3][2] < 23],
        indexing="ij",
    )
    i, j, k = i.ravel(), j.ravel(), k.ravel()
    u = (k - ref[2, 1] * j - ref[2, 2] * i - ref[2, 3]) / ref[2, 0]
    q = ref @ np.stack([u, j, i, np.ones_like(u)])
    good = (
        (u >= 0)
        & (u < x.shape[0] - 1)
        & (q[0] >= 0)
        & (q[0] <= b.shape[0] - 1)
        & (q[1] >= 0)
        & (q[1] <= b.shape[1] - 1)
    )
    return np.stack([u[good], j[good], i[good]]), q[:3, good]


def controls(view, cross, centre):
    p, q = intersections(view, cross, centre)
    data = view[0]
    target = cross[0]
    slope = cross[1][2, 1] / (cross[1] @ np.linalg.inv(view[1]))[2, 0]
    steps = np.arange(-12, 13, 1.0)
    on = (p[0] > 12 * abs(slope) + 1) & (p[0] < data.shape[0] - 2 - 12 * abs(slope))
    p, q = p[:, on], q[:, on]
    vals = []
    for parity in (0, 1):
        use = p[2].astype(int) % 2 == parity
        if use.sum() < 200:
            return {"available": False}
        rows = p[:, use]
        cor = q[:, use]
        a = map_coordinates(target, cor, order=1, output=float)
        series = []
        for step in steps:
            sag = rows + np.array([step * slope, 0, 0])[:, None]
            delta = np.linalg.inv(view[1])[:3, 0] * step * slope - [0.0, step, 0.0]
            src = cor + (cross[1][:3, :3] @ delta)[:, None]
            x = map_coordinates(data, sag, order=1, output=float)
            y = map_coordinates(target, src, order=1, output=float, mode="nearest") if step else a
            series.append(corr(x, y))
        vals.append(series)
    best = int(np.argmax(vals[0]))
    return {
        "available": True,
        "train": vals[0],
        "check": vals[1],
        "trial": int(steps[best]),
        "gain": vals[1][best] - vals[1][len(steps) // 2],
    }


def unstable(row):
    return row["available"] and abs(row["trial"]) >= 3 and row["gain"] > 0.065


def run(root, prior, previous, volumes, base, out):
    info = document(out / "audit.json")
    views, _, _ = registered(root, volumes, base, previous)
    meshes = surfaces(out / "parent.npz")
    tests = {}
    for key in info["label_ids"]:
        v = meshes[key].points
        centre = np.median(v, axis=0)
        r = controls(views["source"], views["cross"], centre)
        r["unstable"] = unstable(r)
        tests[key] = r
        print(key, r.get("trial"), round(r.get("gain", 0), 3), r["unstable"])
    focus = document(out / "inputs.json")["focus"]
    window = controls(views["source"], views["cross"], focus)
    window["unstable"] = unstable(window)
    put(out / "pose.json", {"audit": sealed(out / "audit.json"), "trials": tests, "focus": window})


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
