"""Preserve the prior assembly exactly outside a reviewed window and update real plane cuts."""

import sys
from pathlib import Path

import numpy as np
from local05 import document, put, save, sealed, surfaces, verify

# isort: split

from canonical import copy_checked
from check05 import choose
from refine04 import Plane, contours, inventory, seed

from trasluz.mesh.distance import signed_distance_to_surface


def outside(mesh, centre, radii):
    # Compare the multiset of full triangles, insensitive to reindexing and cyclic starts.
    p = mesh.points
    far = np.linalg.norm((p - centre) / radii, axis=1) > 1.02
    t = mesh.triangles
    xyz = p[t[far[t].all(1)]]
    if not len(xyz):
        raise ValueError("No protected surface")
    first = np.lexsort(xyz.transpose(2, 0, 1))[..., 0]
    rows = xyz[np.arange(len(xyz))[:, None], (first[:, None] + np.arange(3)) % 3]
    return np.sort(np.ascontiguousarray(rows).reshape(-1, 9).view("V72").ravel())


def update(root, parent, out):
    rev = verify(root, parent)
    cfg = document(out / "inputs.json")
    scores = document(out / "scores.json")
    finish = document(out / "finish.json")
    key = choose(scores["scores"])
    if (
        not key
        or key != scores["choice"]
        or cfg["parent"] != sealed(parent / "release04.json")
        or scores["finish"] != sealed(out / "finish.json")
        or finish["meshes"] != sealed(out / "candidates.npz")
    ):
        raise ValueError("Missing support or changed source")
    parts = surfaces(parent / "gold.npz")
    old = parts["sacrum"]
    new = surfaces(out / "candidates.npz")[key]
    centre = np.asarray(cfg["focus"])
    radii = np.asarray(cfg["request"]["radii"])
    if not np.array_equal(outside(old, centre, radii), outside(new, centre, radii)):
        raise ValueError("Non-local edit")
    parts["sacrum"] = new
    for patch in surfaces(parent / "local.npz").values():
        if signed_distance_to_surface(patch.points, new).min() <= 0.2:
            raise ValueError("New conflict with local signal")
    seed(parent / "inventory.json")
    report = inventory(root, parts)
    if not report["passed"]:
        raise ValueError(report["failures"])
    print("inventory passed", key, flush=True)
    put(out / "inventory.json", report)
    for name in ("guide.json", "marks.json", "support.json", "signals.npz", "local.npz"):
        if copy_checked(parent / name, out / name) != rev["files"][name]:
            raise ValueError("Changed support")
    if copy_checked(parent / "gold.npz", out / "parent.npz") != rev["files"]["gold.npz"]:
        raise ValueError("Changed prior")
    template = document(root / "release.json")["files"]["gold.blend"]
    if copy_checked(root / "gold.blend", out / "parent.blend") != template:
        raise ValueError("Changed image template")
    digest = save(out / "gold.npz", parts)
    put(
        out / "revision.json",
        {
            "parent": cfg["parent"],
            "prior": sealed(out / "parent.npz"),
            "gold": digest,
            "inventory": sealed(out / "inventory.json"),
            "choice": key,
            "scores": sealed(out / "scores.json"),
            "changed": ["sacrum"],
            "protected": True,
        },
    )
    update_planes(parent, out, new)


def update_planes(parent, out, new):
    pack = document(parent / "planes.json")
    cards = document(out / "guide.json")["cards"]
    changed = []
    for row, c in zip(pack["sections"], cards, strict=True):
        if not c["accepted"] or (c["series"], c["slice"]) != (row["series"], row["slice"]):
            raise ValueError("Wrong card")
        groups = row["groups"]
        groups.pop("Prior", None)
        old = groups.get("Bone", {}).pop("sacrum", [])
        plane = Plane(np.empty((1, 1)), np.array(c["matrix"]), 1.0)
        lines = [a[:-1].round(4).tolist() for a in contours(new, plane) if len(a) > 3]
        if old != lines:
            changed.append(row["n"])
        if lines:
            groups.setdefault("Bone", {})["sacrum"] = lines
        if old:
            groups["Prior"] = {"sacrum": old}
    pack.update(
        gold=sealed(out / "gold.npz"),
        baseline=sealed(out / "parent.npz"),
        comparison=sealed(parent / "planes.json"),
        changed_records=changed,
    )
    put(out / "planes.json", pack)
    print("registered", len(cards), flush=True)


if __name__ == "__main__":
    update(*map(Path, sys.argv[1:]))
