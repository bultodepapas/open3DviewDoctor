"""What the checks say about the pipeline's own surfaces: they must pass, or a limit is too tight.

python calibrate.py <work folder> <out.jsonl>
"""

from __future__ import annotations

import json
import sys
from multiprocessing import Pool
from pathlib import Path

from studies import group

from trasluz.core.structures import State, Tier
from trasluz.modeler import rules
from trasluz.modeler.rundir import RunFolder


def job(task):
    name, folder = task
    run, rows = RunFolder(folder), []
    for key in run.shown():
        n = run.numbers(key)
        v = rules.judge(key, "main", "surface", n, tier=Tier.B, state=State.CARE, measured=n)
        rows.append({"study": name, "class": group(key), "key": key, "decision": v.decision,
                     "reasons": v.reasons, "filled": run.filled(key), **n})  # fmt: skip
    return rows


def main() -> None:
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    runs = json.loads((work / "runs.json").read_text())
    tasks = [(n, work / "space/private/runs" / r / "out") for n, r in runs.items()]
    with Pool(8) as pool:
        rows = [r for part in pool.imap(job, tasks) for r in part]
    out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    for r in rows:
        if r["decision"] != "measured":
            print(r["study"], r["key"], r["decision"], r["reasons"])
    print(len(rows), "surfaces")
    for name in ("volume_change_pct", "voxel_change_pct", "label_p95_voxels", "label_max_voxels", "outline_p95_px",
                 "added_max_px", "removed_max_px", "voxel_depth_max_px", "shift_in_slice_px",
                 "shift_across_mm", "crossing_triangles"):  # fmt: skip
        values = sorted(abs(r[name]) for r in rows if r.get(name) is not None)
        print(f"{name:22s} median {values[len(values) // 2]:.3f}  95 % {values[int(0.95 * len(values))]:.3f}  max {values[-1]:.3f}")


if __name__ == "__main__":
    main()
