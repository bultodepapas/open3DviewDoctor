"""How uncertain is the surface along the slice axis? From the rows of compare.py.

python ends.py <method> <out.jsonl> [more.jsonl ...]
"""

from __future__ import annotations

import sys

import numpy as np
from tables import load


def main(method, *paths):
    rows = [r for p in paths for r in load(p) if r["method"] == method and not r["missing"]]
    print(f"{method}: figures in slice intervals (and mm)")
    for step in (5, 4, 0, -5):
        for cls in ("vertebra", "disc", "canal"):
            some = [r for r in rows if r["step"] == step and r["class"] == cls]
            if not some:
                continue
            gap = np.array([r["slice_mm"] for r in some])
            ends = np.abs([r["end_errors"] for r in some]) / gap[:, None]
            half = (ends <= 0.5).mean()
            line = f"step {step:2d} {cls:9s} n={len(some):3d}  ends: median {np.median(ends):.2f}"
            line += (
                f" p95 {np.quantile(ends, 0.95):.2f} max {ends.max():.2f}, within half {half:.0%}"
            )
            line += f", within one {(ends <= 1).mean():.0%} |"
            for name in ("through_mean", "through_p95", "through_max"):
                x = np.array([r[name] for r in some])
                line += f" {name} {np.mean(x / gap):.2f} ({x.mean():.2f} mm), worst {np.max(x / gap):.2f};"
            print(line)


if __name__ == "__main__":
    main(*sys.argv[1:])
