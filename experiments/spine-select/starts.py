"""The thick series of each patient and the outlines both starting models give on them.

    python starts.py <out> --cases 142 162 --spider <folder with case-N/images, case-N/masks>
    python starts.py <out> --cases 142 162 --from <folder already made by thick-slice/series.py> [--labels <folder> ...]

Series come from ``experiments/thick-slice/series.py`` (sagittal, coronal and axial T2 of 4.5 mm simulated
from the thin scan; the real thick T1 and T2). Two starts are segmented, each as the pipeline does it:
``spine`` (total_mr and the spine model) and ``ts`` (total_mr and vertebrae_mr: what the pipeline falls back
to when the spine model is not installed). Labels that exist are linked, not made again.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "thick-slice"))

FILES = ("thin.nii.gz", "truth.nii.gz", "motion.json")
SERIES = ("sag", "cor", "ax", "t1", "t2")
SEGMENTED = ("sag", "cor")


def link(source: Path, goal: Path) -> bool:
    if goal.exists() or not source.exists():
        return goal.exists()
    goal.parent.mkdir(parents=True, exist_ok=True)
    goal.symlink_to(source.resolve())
    return True


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--cases", type=int, nargs="+", required=True)
    p.add_argument("--spider", type=Path)
    p.add_argument("--from", dest="made", type=Path)
    p.add_argument("--labels", type=Path, nargs="*", default=[], help="<folder>/<case>/<series>[/spine]")
    p.add_argument("--no-model", action="store_true")
    a = p.parse_args()
    for case in a.cases:
        here = a.out / str(case)
        here.mkdir(parents=True, exist_ok=True)
        if a.made:
            for name in FILES:
                link(a.made / str(case) / name, here / name)
            for s in SERIES:
                link(a.made / str(case) / s / "image.nii.gz", here / s / "image.nii.gz")
        elif not (here / "motion.json").exists():
            from series import make

            make(a.spider, a.out, case)
        for folder in a.labels:
            for s in SEGMENTED:
                for q in (folder / str(case) / s / "spine", folder / str(case) / s):
                    if (q / "provenance.json").exists():
                        link(q, here / s / "spine")
                        break
        print(case, "series ready", flush=True)
    if a.no_model:
        return
    from trasluz.segment import segment

    program = os.environ["TRASLUZ_SPINE_BIN"]
    for start in ("spine", "ts"):
        if start == "ts":
            os.environ.pop("TRASLUZ_SPINE_BIN", None)
        else:
            os.environ["TRASLUZ_SPINE_BIN"] = program
        for case in a.cases:
            for s in SEGMENTED:
                out = a.out / str(case) / s / start
                if (out / "provenance.json").exists():
                    continue
                clock = time.time()
                done = segment(a.out / str(case) / s / "image.nii.gz", out, "total_mr", allow_preview=False)
                models = sorted({q.model for q in done.table.structures})
                print(case, s, start, round(time.time() - clock), "s", models, flush=True)
    print("finished", flush=True)


if __name__ == "__main__":
    main()
