"""Replay the peripheral-only signal control on every acquired plane."""

import sys
from pathlib import Path

import numpy as np
from compare_signal import held_core

# isort: split
from canonical import copy_checked
from scanner import NAMES, document, fractions, inputs, run, sealed


class ParentSignal:
    def __init__(self, old, new, gold):
        a, self.guide, self.geom = inputs(old)
        b, guide, _ = inputs(new)
        self.old = old
        self.run = document(old / "results.json")
        if (
            a["stacks"] != b["stacks"]
            or self.guide != guide
            or a["release"] != sealed(gold / "previous-release.json")
            or b["release"] != sealed(gold / "release.json")
            or self.run["geometry"] != sealed(old / "geometry.json")
            or tuple(self.run["columns"]) != NAMES
        ):
            raise ValueError("Unpaired scanner")
        self.provenance = {
            "mode": "fixed_center",
            "parent_results": sealed(old / "results.json"),
            "parent_release": a["release"],
            "current_release": b["release"],
        }

    def __call__(self, k, shape, idx, x, window):
        row = self.run["series"][k]
        if row["window"] != window:
            raise ValueError("Mismatched calibration")
        q, y, *_ = fractions(self.old, self.guide, self.geom, k, shape)
        parent = np.zeros_like(x)
        _, left, right = np.intersect1d(
            np.ravel_multi_index(q, shape), np.ravel_multi_index(idx, shape), return_indices=True
        )
        parent[right] = y[left]
        return held_core(parent, x), np.array(row["weights"])


def replay(old, new, gold, out, volumes):
    control = ParentSignal(old, new, gold)
    plan, _, geom = inputs(new)
    if (
        plan["files"]["gold.blend"] != sealed(new / "gold.blend")
        or sealed(new / "world.npz") != document(new / "extracted.json")["world"]
    ):
        raise ValueError("Changed extraction")
    out.mkdir(mode=0o700)
    (out / "fractions").mkdir(mode=0o700)
    for name in (
        "scan.json",
        "guide.json",
        "geometry.json",
        "extracted.json",
        "world.npz",
        "gold.blend",
    ):
        copy_checked(new / name, out / name)
    for k in geom["files"]:
        name = "fractions/" + k + ".npz"
        copy_checked(new / name, out / name)
    run(out, volumes, control)


if __name__ == "__main__":
    replay(*map(Path, sys.argv[1:]))
