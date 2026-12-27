"""Tables from the rows of reach.py: python reach_tables.py <rows.jsonl> [--margins]"""

from __future__ import annotations

import json
import sys
from collections import defaultdict

import numpy as np

METHODS = ("fixed 0.5", "fixed 0.75", "fixed 1", "chosen")
REACH = {"0.5": "fixed 0.5", "0.75": "fixed 0.75", "1": "fixed 1"}


def by_patient(rows, value) -> float:
    """Mean over structures and positions within a patient, then over patients."""
    patients = defaultdict(list)
    for r in rows:
        patients[r["study"]].append(value(r))
    return float(np.mean([np.mean(v) for v in patients.values()]))


def load(path):
    at = defaultdict(dict)
    with open(path) as f:
        for r in map(json.loads, f):
            at[r["study"], r["step"], r["phase"], r["label"]][r["method"]] = r
    return at


def result(at) -> None:
    rows = {m: [d[m] for d in at.values()] for m in METHODS}
    classes = [*sorted({r["class"] for r in rows["chosen"]}), "all"]
    for value in ("mean", "p95", "max", "mean_voxels", "map_volume_pct", "mesh_volume_pct"):
        print(f"\n{value:16s}{'n':>5s}" + "".join(f"{m:>12s}" for m in METHODS))
        for c in classes:
            mine = {m: [r for r in rows[m] if c in ("all", r["class"])] for m in METHODS}
            cells = "".join(
                f"{by_patient(mine[m], lambda r, v=value: r[v]):12.3f}" for m in METHODS
            )
            print(f"{c:16s}{len(mine['chosen']):5d}{cells}")
    print("\nstructures: chosen against fixed 0.5")
    for c in classes:
        pairs = [
            (d["fixed 0.5"], d["chosen"]) for d in at.values() if c in ("all", d["chosen"]["class"])
        ]
        reaches = [b["reach"] for _, b in pairs]
        ratio = np.array([b["mean"] / a["mean"] - 1 for a, b in pairs])
        fell = [sum(not x[i]["filled"] for x in pairs) for i in (0, 1)]
        kept = [r for r, (_, b) in zip(ratio, pairs, strict=True) if b["reach"] != 0.5]
        few = sum(b["hold_out"]["result"] == "too_few_slices" for _, b in pairs)
        print(f"{c:12s} n {len(pairs):4d}  reach 0.5/0.75/1: {reaches.count(0.5)}/{reaches.count(0.75)}/{reaches.count(1.0)}"
              f"  too few slices {few}  closer by >5 %: {(ratio < -0.05).sum()}  further by >5 %: {(ratio > 0.05).sum()}"
              f"  mean change where changed {100 * np.mean(kept) if kept else 0:+.1f} %  back to repeated slices {fell[0]} -> {fell[1]}")  # fmt: skip
    print("\nper patient, mean error: fixed 0.5 -> chosen")
    for s in sorted({k[0] for k in at}):
        a, b = (
            by_patient([d[m] for k, d in at.items() if k[0] == s], lambda r: r["mean"])
            for m in ("fixed 0.5", "chosen")
        )
        print(f"  {s:12s} {a:.3f} -> {b:.3f}  {100 * (b / a - 1):+.1f} %")


def margins(at) -> None:
    """What other margins and other smallest numbers of outlines would have chosen."""
    print("margin  outlines   mean   p95    max   changed  >5 % closer / further   against 0.5")
    base = by_patient([d["fixed 0.5"] for d in at.values()], lambda r: r["mean"])
    for outlines in (5, 7, 9):
        for margin in (0, 0.02, 0.05, 0.1, 0.2):
            picked, ratio = [], []
            for d in at.values():
                test, way = d["chosen"]["hold_out"], "0.5"
                if test["error_mm"] and d["chosen"]["slices"] >= outlines:
                    e = test["error_mm"]
                    best = min(e, key=e.get)
                    way = best if e[best] < (1 - margin) * e["0.5"] else "0.5"
                picked.append(d[REACH[way]])
                if way != "0.5":
                    ratio.append(picked[-1]["mean"] / d["fixed 0.5"]["mean"] - 1)
            m, p, x = (by_patient(picked, lambda r, v=v: r[v]) for v in ("mean", "p95", "max"))
            r = np.array(ratio)
            print(f"{margin:5.2f} {outlines:6d} {m:9.4f} {p:6.3f} {x:6.3f} {len(r):6d}   {(r < -0.05).sum():4d} / {(r > 0.05).sum()}"
                  f"      {100 * (m / base - 1):+.2f} %")  # fmt: skip
    best = by_patient(
        [min((d[m] for m in REACH.values()), key=lambda r: r["mean"]) for d in at.values()],
        lambda r: r["mean"],
    )
    print(
        f"best reach for each, known only with the truth: {best:.4f} ({100 * (best / base - 1):+.2f} %)"
    )


if __name__ == "__main__":
    data = load(sys.argv[1])
    margins(data) if "--margins" in sys.argv else result(data)
