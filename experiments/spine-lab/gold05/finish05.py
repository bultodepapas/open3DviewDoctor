"""Restore untouched vertices at full precision, fair only a local seam and recheck it."""

import sys
from pathlib import Path

import numpy as np
from local05 import TriangleMesh, document, mesh_stats, put, save, sealed, split, surfaces
from scipy.spatial import cKDTree

# isort: split

from disc13 import adjacency

from trasluz.mesh.contact import self_crossings


def finish(merged, parent, patch, centre, radii, steps=18):
    delta, idx = cKDTree(parent.points.astype("f")).query(merged.points)
    v = merged.points.copy()
    old = delta == 0
    v[old] = parent.points[idx[old]]
    d2 = cKDTree(patch.points).query(v)[0]
    seam = ~old & (d2 > 1e-6)
    if not seam.any() or np.any(np.linalg.norm((v[~old] - centre) / radii, axis=1) > 1.01):
        raise ValueError("Outside the proposal or missing seam")
    g = adjacency(merged)
    distance = cKDTree(v[seam]).query(v)[0]
    w = np.maximum(0.0, 1.0 - (distance / 1.8) ** 2) ** 2
    w[~old] = np.maximum(w[~old], 0.46)
    w[np.linalg.norm((v - centre) / radii, axis=1) > 1] = 0
    local = np.flatnonzero(w > 0)
    weights = w[local, None]
    sub = g[local]
    for _ in range(steps):
        v[local] += 0.5 * weights * (sub @ v - v[local])
    return TriangleMesh(v, merged.triangles)


def evaluate(out):
    cfg = document(out / "inputs.json")
    info = document(out / "union.json")
    if (
        info["proposal"] != cfg["staged"]
        or info["proposal"] != sealed(out / "proposal.npz")
        or info["result"] != sealed(out / "merged.npz")
    ):
        raise ValueError("Unbound union")
    src = surfaces(out / "proposal.npz")
    focus = np.array(cfg["focus"])
    radii = np.array(cfg["request"]["radii"])
    reports = {}
    candidates = {}
    for key, raw in surfaces(out / "merged.npz").items():
        m = finish(raw, src["base"], src[key], focus, radii)
        t = m.triangles
        near = (np.linalg.norm((m.points - focus) / radii, axis=1) < 1.3)[t].any(1)
        hits = self_crossings(TriangleMesh(m.points, t[near]))
        st = mesh_stats(m)
        report = {
            "closed": st.watertight,
            "pieces": len(split(m)),
            "crossings": len(hits),
            "minimum_area": float(np.linalg.norm(m.area_vectors(), axis=1).min()),
        }
        print(key, report, flush=True)
        if (
            st.watertight
            and report["pieces"] == 1
            and not len(hits)
            and report["minimum_area"] > 1e-12
        ):
            candidates[key] = m
        reports[key] = report
    if not candidates:
        raise ValueError("No valid candidate")
    put(
        out / "finish.json",
        {
            "union": sealed(out / "union.json"),
            "checks": reports,
            "meshes": save(out / "candidates.npz", candidates),
        },
    )


if __name__ == "__main__":
    evaluate(Path(sys.argv[1]))
