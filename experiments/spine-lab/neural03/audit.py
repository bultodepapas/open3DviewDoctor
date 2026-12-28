"""Re-read image samples at the final smoothed crossings, preserving failures."""

import sys
from pathlib import Path

import numpy as np
from bundles import paired, select
from field import DISCS, SERIES, Grid, axes, document, put, sealed
from routes import Review


def run(old, out, volumes):
    g = Grid(out)
    if document(out / "basis.json")["files"]["release.json"] != sealed(old / "release.json"):
        raise ValueError("Unmatched reference")
    review = Review(old, volumes)
    guides = document(out / "guides.json")
    trials = document(out / "trials.json")
    if (
        guides["geometry"] != sealed(out / "guides.npz")
        or guides["trials"] != sealed(out / "trials.json")
        or guides["basis"] != sealed(out / "basis.json")
    ):
        raise ValueError("Changed trial")
    results = {}
    for k, r in guides["records"].items():
        p = np.asarray(r["path"])
        n = r["level"]
        row = {"method": r["method"], "level": n, "bank": r["bank"], "hits": [], "pairs": []}
        if n < 6:
            options = trials["trials"][k]
            if r["method"] != select(options):
                raise ValueError("Nonreproducible selection")
            c, rot = axes(g.meshes[DISCS[n]])
            local = (g.centre(c[2] + np.arange(-6, 32)) - c) @ rot.T
            x0 = np.interp(17, local[:, 2], local[:, 0])
            for stack in SERIES:
                for h in review.audit(stack, p):
                    x = abs(float((np.array(h["xyz"]) - c) @ rot[0]) - x0)
                    if 9 <= x <= 24 and h["index"] >= r["exit_index"]:
                        row["hits"].append(h)
            row["pairs"] = paired(row)
            row["baseline"] = paired(options["geometry"])
            row["axial"] = [
                h["card"] for h in row["hits"] if h["series"].startswith("ax") and not h["oblique"]
            ]
            print(k, row["method"], row["baseline"], row["pairs"], row["axial"], flush=True)
        results[k] = row
    put(out / "audit.json", {"guides": sealed(out / "guides.json"), "records": results})


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
