"""Try a bounded rollback of the parent's proposal. Freeze the rest and allow abstention."""

import sys
from pathlib import Path

import numpy as np
from evidence06 import document, project, put, registered, sealed, surfaces
from scipy import ndimage as ndi

# isort: split
from check05 import choose, compare
from disc13 import adjacency
from local05 import SERIES
from refine04 import TriangleMesh, load_views, save

from trasluz.core.volume import Volume
from trasluz.mesh.voxelise import revoxelise


def differences(v, old):
    def rows(a):
        return np.ascontiguousarray(a, dtype="f8").view("V24").ravel()

    return ~np.isin(rows(v), rows(old))


def occupancy(mask, points, label):
    data, inv = mask
    return ndi.map_coordinates(
        (data == label).astype("f"), project(points, inv).T, order=1, mode="constant", cval=0.0
    )


def trials(mesh, prior, masks, label):
    p = mesh.points
    active = np.flatnonzero(differences(p, prior.points))
    if not len(active):
        raise ValueError("No prior proposal")
    n = mesh.point_normals()[active]
    pts = p[active]
    # Only seed a contraction where both predictions give the inside probe low weight.
    weight = np.maximum.reduce([occupancy(m, pts - 0.18 * n, label) for m in masks.values()])
    shrink = np.clip((0.52 - weight) / 0.52, 0, 1)
    g = adjacency(mesh)[active][:, active]
    for _ in range(6):
        shrink = 0.5 * (shrink + g @ shrink)
    motion = np.zeros_like(p)
    motion[active] = -n * shrink[:, None]
    for _ in range(4):
        motion[active] = 0.5 * (motion[active] + g @ motion[active])
    out = {"keep": mesh}
    for i, strength in enumerate((0.15, 0.3, 0.5, 0.7), 1):
        candidate = TriangleMesh(p + strength * motion, mesh.triangles)
        if ((candidate.area_vectors() * mesh.area_vectors()).sum(1) > 0).all():
            out["trim" + str(i)] = candidate
    return out


def robustness(options, masks, label, centre, radii):
    grid = np.eye(4)
    grid[:3, :3] *= 0.5
    grid[:3, 3] = centre - radii
    shape = tuple(np.ceil(4 * radii).astype(int) + 1)
    frame = Volume(np.zeros(shape, bool), grid)
    p = project(np.indices(shape).reshape(3, -1).T, grid)
    use = np.linalg.norm((p - centre) / radii, axis=1) <= 1
    p = p[use]
    a = occupancy(masks["native"], p, label) > 0.5
    rows = {}
    for key, m in options.items():
        inside = revoxelise(m, frame).ravel()[use]
        rows[key] = []
        for delta in (0.0, -0.5, 0.5, 1.0):
            b = occupancy(masks["other"], p - [0.0, delta, 0.0], label) > 0.5
            rows[key].append([int((inside & ~(a | b)).sum()), int((b & ~a & ~inside).sum())])
    return rows


def prefer(robust, scores, stable):
    if not stable:
        return "keep"
    baseline = np.array(robust["keep"])
    best = 0
    choice = "keep"
    for key, row in robust.items():
        delta = baseline - np.array(row)
        if key == "keep" or choose({key: scores[key]}) is None:
            continue
        # Require fewer unsupported points even at shifted positions. Bound the
        # loss of companion-only support against a fixed control, including zero shift.
        if (
            delta[0, 0] <= 0
            or delta[:, 0].min() < 0
            or np.any(-delta[:, 1] > 0.05 * np.maximum(baseline[:, 1], 1))
        ):
            continue

        def quality(k, s):
            values = [v["contrast"] for v in scores[k].get(s, [])]
            return np.median(values) if values and np.isfinite(values).all() else np.nan

        if not all(quality(key, s) >= quality("keep", s) - 0.015 for s in SERIES):
            continue
        gain = float((delta[:, 0] + delta[:, 1]).mean())
        if gain > best:
            best = gain
            choice = key
    return choice


def run(root, prior, previous, volumes, base, out):
    cfg = document(out / "inputs.json")
    pose = document(out / "pose.json")
    _, masks, _ = registered(root, volumes, base, previous)
    mesh = surfaces(out / "parent.npz")["sacrum"]
    old = surfaces(previous / "parent.npz")["sacrum"]
    label = document(out / "audit.json")["label_ids"]["sacrum"]
    opts = trials(mesh, old, masks, label)
    counts = robustness(
        opts, masks, label, np.array(cfg["focus"]), np.array(cfg["request"]["radii"])
    )
    print(counts, flush=True)
    views = load_views(root, volumes, SERIES)
    scores = compare(views, old, opts)
    choice = prefer(counts, scores, pose["focus"]["available"] and not pose["focus"]["unstable"])
    print("choice", choice)
    put(
        out / "fit.json",
        {
            "pose": sealed(out / "pose.json"),
            "gaps": sealed(out / "gaps.json"),
            "choice": choice,
            "scores": scores,
            "robust": counts,
            "trials": save(out / "trials.npz", opts),
        },
    )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
