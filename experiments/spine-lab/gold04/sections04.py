"""Sections of the actual surfaces, never a projected silhouette."""

import sys
from pathlib import Path

import numpy as np
from refine04 import DISCS, Plane, contours, document, put, save, sealed, surfaces

# isort: split
from axial04 import locations
from canonical import copy_checked
from field import BONES

from trasluz.mesh.distance import signed_distance_to_surface


def qualified(r):
    return (
        len(r["hits"]) == len(r["contrast"]) == len(r["signal"]) == 4
        and all(r["hits"].values())
        and min(r["signal"]) > 0.225
        and min(r["contrast"]) > 0.08
    )


def select(old, out):
    new = surfaces(out / "gold.npz")
    support = document(out / "support.json")
    if (
        sealed(out / "signals.npz") != support["geometry"]
        or support["base"] != sealed(old / "release.json")
        or sealed(old / "marks.json") != support["marks"]
    ):
        raise ValueError("Different support")
    keep = {}
    for k, m in surfaces(out / "signals.npz").items():
        r = support["patches"][k]
        if not qualified(r):
            continue
        if any(
            signed_distance_to_surface(m.points, new[key]).min() <= 0.2
            for key in (*DISCS, *BONES, "spinal_cord")
        ):
            continue
        keep[k] = m
    return keep


def make(old, out):
    rev = document(out / "revision.json")
    gold = surfaces(out / "gold.npz")
    if (
        rev["parent"] != sealed(old / "release.json")
        or rev["gold"] != sealed(out / "gold.npz")
        or sealed(out / "inventory.json") != rev["inventory"]
        or not document(out / "inventory.json")["passed"]
    ):
        raise ValueError("Invalid revision")
    base = document(old / "release.json")["files"]
    for src, dest in [
        ("gold.blend", "parent.blend"),
        ("gold.npz", "parent.npz"),
        ("guide.json", "guide.json"),
        ("marks.json", "marks.json"),
    ]:
        if base[src] != copy_checked(old / src, out / dest):
            raise ValueError("Parent changed")
    selected = select(old, out)
    if not selected:
        raise ValueError("Abstain. No eligible support regions.")
    print("selected", list(selected), flush=True)
    sha = save(out / "local.npz", selected)
    cards = document(out / "guide.json")["cards"]
    prior = surfaces(out / "parent.npz")
    stacks = document(old / "registration.json")["stacks"]
    records = []
    marks = document(out / "marks.json")["items"]
    for i, c in enumerate(cards, 1):
        info = stacks[c["series"]]
        if not info["accepted"]:
            raise ValueError("Excluded plane")
        pl = Plane(np.empty((1, 1)), np.array(c["matrix"]), info["thickness"])
        groups = {}

        def add(group, key, m, pl=pl, groups=groups):
            lines = [p[:-1].round(4).tolist() for p in contours(m, pl) if len(p) > 3]
            if lines:
                groups.setdefault(group, {})[key] = lines

        for label, keys in [
            ("Bone", BONES),
            ("Disc", DISCS),
            ("Space", ["spinal_canal"]),
            ("Cord", ["spinal_cord"]),
        ]:
            for k in keys:
                add(label, k, gold[k])
        for k, m in selected.items():
            add("Signal", k, m)
        add("Prior", DISCS[-1], prior[DISCS[-1]])
        file = old / c["file"]
        if Path(c["file"]).name != c["file"] or base[c["file"]] != sealed(file):
            raise ValueError("Image changed")
        extra = locations(c, i, groups, marks, file)
        if extra:
            groups["Marks"] = extra
        records.append({"n": i, "series": c["series"], "slice": c["slice"], "groups": groups})
    put(
        out / "planes.json",
        {
            "sections": records,
            "gold": sealed(out / "gold.npz"),
            "local": sha,
            "review": sealed(out / "support.json"),
            "parent": sealed(out / "parent.blend"),
            "guide": sealed(out / "guide.json"),
        },
    )


if __name__ == "__main__":
    make(*map(Path, sys.argv[1:]))
