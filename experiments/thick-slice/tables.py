"""Group the rows of compare.py: mean over structures within a case, then over cases.

    python tables.py <out.jsonl> [more.jsonl ...]

step 5 and 4: every 5th or 4th thin slice. step 0: the published thick-slice T2 mask. step -5:
slices with thickness (majority label over five thin slices). "end" is how far the structure
reaches past its true end along the slice axis, over both ends (mm).
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict

import numpy as np

COLUMNS = ("mean", "p95", "max", "through_mean", "through_p95", "inplane_mean", "inplane_p95")


def load(path):
    return [json.loads(line) for line in open(path)]


def per_case(rows, value):
    """Average within a case first, so a case with more structures or phases does not count more."""
    groups = defaultdict(list)
    for r in rows:
        x = value(r)
        if x is not None:
            groups[r["case"]].append(x)
    return np.array([np.mean(v) for v in groups.values()])


def main(*paths):
    rows = [r for path in paths for r in load(path)]
    for step in (5, 4, 0, -5):
        for cls in ("vertebra", "disc", "canal"):
            some = [r for r in rows if r["step"] == step and r["class"] == cls]
            if not some:
                continue
            print(
                f"\nstep {step}, {cls}: {len({r['case'] for r in some})} cases, slices "
                f"{min(r['slice_mm'] for r in some):.2f}-{max(r['slice_mm'] for r in some):.2f} mm"
            )
            print(
                f"{'method':20s}"
                + "".join(f"{c[:12]:>13s}" for c in COLUMNS)
                + f"{'dice':>8s}{'vol%':>8s}{'|vol|%':>8s}{'end':>7s}{'|end|':>7s}{'endmax':>7s}{'miss':>5s}{'s':>6s}"
            )
            for m in dict.fromkeys(r["method"] for r in some):
                q = [r for r in some if r["method"] == m]
                ok = [r for r in q if not r["missing"]]
                ends = [e for r in ok for e in r["end_errors"]]
                print(
                    f"{m:20s}"
                    + "".join(f"{per_case(ok, lambda r, c=c: r[c]).mean():13.3f}" for c in COLUMNS)
                    + f"{per_case(q, lambda r: r['dice']).mean():8.4f}"
                    + f"{per_case(ok, lambda r: r['volume_pct']).mean():8.2f}"
                    + f"{per_case(ok, lambda r: abs(r['volume_pct'])).mean():8.2f}"
                    + f"{np.mean(ends):7.2f}{np.mean(np.abs(ends)):7.2f}{np.max(np.abs(ends)):7.2f}"
                    + f"{len(q) - len(ok):5d}{np.mean([r['seconds'] for r in q]):6.1f}"
                )


if __name__ == "__main__":
    main(*sys.argv[1:])
