"""Smooth only focal, reviewed joint irregularities in a common world frame."""

import sys
from pathlib import Path

import numpy as np
from refine04 import (
    DISCS,
    TriangleMesh,
    compare,
    document,
    inventory,
    load_views,
    put,
    save,
    sealed,
    seed,
    split,
    surfaces,
)
from scipy.spatial import cKDTree

# isort: split
from canonical import copy_checked
from field import BONES


def shared(p, review):
    # The same smooth compact displacement field on both touching surfaces.
    total = np.zeros_like(p, dtype=float)
    for c, vector, extent in review:
        r2 = np.sum((p - c) ** 2, axis=1) / extent**2
        total += np.maximum(1 - r2, 0)[:, None] ** 3 * vector
    return total


def detach(mesh):
    """Leave coincident seams and large components for manual adjudication."""
    keep, *others = split(mesh)
    if not others:
        return mesh, []
    tree = cKDTree(keep.points)
    detached = []
    remove = np.zeros(len(mesh.points), bool)
    original = cKDTree(mesh.points)
    for m in others:
        if len(m.points) < 0.01 * len(keep.points) and tree.query(m.points)[0].min() > 0.1:
            detached.append(m)
            remove[original.query(m.points)[1]] = True
    if not detached:
        return mesh, []
    if remove.sum() != sum(len(m.points) for m in detached):
        raise ValueError("Ambiguous island")
    remap = np.cumsum(~remove) - 1
    flag = remove[mesh.triangles]
    if (flag.any(1) != flag.all(1)).any():
        raise ValueError("Connected faces")
    return TriangleMesh(mesh.points[~remove], remap[mesh.triangles[~flag.any(1)]]), detached


def soften(mesh, mid, M, xy):
    # Roll the local tip back toward the intermediate proposal. Keep the
    # adjoining sagittal plane and locked endplate vertices unchanged.
    centre = M[:3, :2] @ xy + M[:3, 3]
    d2 = np.sum((mesh.points - centre) ** 2, axis=1)
    alpha = np.maximum(1 - d2 / 3.9**2, 0) ** 2
    return TriangleMesh(mesh.points + alpha[:, None] * (mid.points - mesh.points), mesh.triangles)


def corrections(rows, cards, mesh):
    result = []
    for s, n, x, y in rows:
        M = np.array(
            next(r for r in cards if r["series"] == s and r["slice"] == n and r["accepted"])[
                "matrix"
            ]
        )
        q = np.linalg.inv(M)
        p = mesh.points @ q[:3, :3].T + q[:3, 3]
        near = np.linalg.norm((p[:, :2] - [x, y]) * np.linalg.norm(M[:3, :2], axis=0), axis=1)
        slab = p[:, 2] * np.linalg.norm(M[:3, 2])
        mid = (near < 1.5) & (abs(slab) < 0.48)
        if mid.sum() < 4:
            continue
        idx = np.flatnonzero(mid)[np.argmin(abs(slab[mid]) + 0.2 * near[mid])]
        origin = mesh.points[idx]
        pts = mesh.points - origin
        # Compare the local tangent height with the surrounding curved patch.
        normal = mesh.point_normals()[idx]
        distance = np.linalg.norm(pts, axis=1)
        ok = (distance > 1.6) & (distance < 3.6) & (mesh.point_normals() @ normal > 0.45)
        if ok.sum() < 12:
            continue
        z = pts[ok] @ normal
        v = (np.eye(3) - np.outer(normal, normal)) @ pts[ok].T
        trend = np.linalg.lstsq(np.c_[np.ones(len(z)), v.T], z, rcond=1e-6)[0][0]
        if abs(trend) < 0.06:
            continue
        result.append((origin, np.clip(trend * 0.45, -0.3, 0.3) * normal, 5.5))
    return result


def revise(old, first, out, volumes, review):
    original = document(first / "revision.json")
    if (
        sealed(first / "gold.npz") != original["gold"]
        or sealed(old / "release.json") != original["parent"]
        or sealed(first / "inventory.json") != original["inventory"]
        or not document(first / "inventory.json")["passed"]
    ):
        raise ValueError("Stale inputs")
    base = surfaces(first / "gold.npz")
    parts = base.copy()
    # Keep unlabelled detached components in a recoverable separate archive.
    other = surfaces(first / "unassigned.npz") if (first / "unassigned.npz").exists() else {}
    for k in BONES:
        keep, removed = detach(base[k])
        if removed and sum(len(a.points) for a in removed) < 0.01 * len(keep.points):
            parts[k] = keep
            other.update({k + "_" + str(i): a for i, a in enumerate(removed)})
    targets = (BONES[-2], DISCS[-2], DISCS[-1])
    req = document(review)
    if req["scene"] != sealed(first / "gold04.blend"):
        raise ValueError("Review for different model")
    fixed = parts.copy()
    if "tip" in req:
        s, n, *xy = req["tip"]
        M = np.array(
            next(
                c["matrix"]
                for c in document(old / "guide.json")["cards"]
                if c["series"] == s and c["slice"] == n
            )
        )
        if original["selected"] != 3 or original["candidates"] != sealed(first / "rims.npz"):
            raise ValueError("Wrong rim")
        parts[DISCS[-1]] = soften(parts[DISCS[-1]], surfaces(first / "rims.npz")["rim2"], M, xy)
    changes = corrections(req["patches"], document(old / "guide.json")["cards"], parts[targets[0]])
    print("Corrections", changes, flush=True)
    for k in targets:
        m = parts[k]
        next_m = TriangleMesh(m.points + shared(m.points, changes), m.triangles)
        if np.any((fixed[k].area_vectors() * next_m.area_vectors()).sum(1) <= 0):
            raise ValueError("Face fold")
        parts[k] = next_m
    for k in set(parts) - set(targets):
        if np.any(shared(parts[k].points, changes)):
            raise ValueError("Affected extra structure " + k)
    if other:
        save(out / "unassigned.npz", other)
    stats = compare(
        [surfaces(old / "gold.npz")[DISCS[-1]], base[DISCS[-1]], parts[DISCS[-1]]],
        load_views(old, volumes, ("source", "t1", "stir")),
    )
    seed(first / "inventory.json")
    check = inventory(old, parts)
    put(out / "inventory.json", check)
    if not check["passed"]:
        raise ValueError(check["failures"])
    for f in ["signals.npz", "support.json", "rims.npz"]:
        copy_checked(first / f, out / f)
    put(
        out / "revision.json",
        {
            "parent": original["parent"],
            "gold": save(out / "gold.npz", parts),
            "prior": sealed(first / "revision.json"),
            "selected": original["selected"],
            "edge": stats,
            "quarantined": list(other),
            "inventory": sealed(out / "inventory.json"),
            "review": sealed(review),
            "patches": [[c.tolist(), v.tolist(), r] for c, v, r in changes],
        },
    )


if __name__ == "__main__":
    revise(*map(Path, sys.argv[1:]))
