"""How well are simulated movements between series found?

    python register_test.py <folder of series.py> --cases 142 162 --companions cor ax
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from outlines import truth_of

from trasluz.core.volume import load_nifti
from trasluz.fuse.register import register

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--cases", nargs="+")
    p.add_argument("--companions", nargs="+", default=["cor", "ax"])
    p.add_argument("--pixel", type=float, default=1.2)
    a = p.parse_args()
    for case in a.cases:
        here = a.root / case
        first, thin = load_nifti(here / "sag/image.nii.gz"), truth_of(a.root, case, "sag")
        ijk = np.argwhere(thin.data > 0)[::997]
        points = thin.index_to_patient(ijk)
        q = np.rint(thin.patient_to_index(first.index_to_patient(np.argwhere(np.ones(first.shape))))).astype(int)
        q = np.clip(q, 0, np.array(thin.shape) - 1)
        inside = (thin.data[tuple(q.T)] > 0).reshape(first.shape)
        for name in a.companions:
            motion = np.array(json.loads((here / "motion.json").read_text())[name])
            clock = time.perf_counter()
            got = register(first, load_nifti(here / name / "image.nii.gz"), inside, a.pixel)
            true = points @ np.linalg.inv(motion)[:3, :3].T + np.linalg.inv(motion)[:3, 3]
            found = points @ got.matrix[:3, :3].T + got.matrix[:3, 3]
            before, after = (np.linalg.norm(x - true, axis=1) for x in (points, found))
            print(f"{case} {name}: moved {before.mean():.2f} mm, left {after.mean():.2f} (p95 {np.percentile(after, 95):.2f}), halves disagree {got.disagreement_mm:.2f}, {got.reason}, {time.perf_counter() - clock:.1f} s", flush=True)
