"""How far off is a registration when its two halves agree? Movements that are known.

    python registration.py [<case folder> ...]

Six phantom registrations (tests/fuse/series_phantom.py) and the series of each simulated case, whose
``motion.json`` holds the movement. Per registration: the mean and the 95th percentile of the error
over points of the structures, beside ``Registration.disagreement_mm``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests/fuse"))

from series_phantom import CENTRE, image, labels, moved
from truth import load_case

from trasluz.fuse.register import register

MOTION = moved([1.2, -0.8, 1.5], degrees=1.5)
SERIES = {"v2": "cor", "v3": "ax"}


def told(name: str, points: np.ndarray, found, true: np.ndarray) -> None:
    there = [points @ m[:3, :3].T + m[:3, 3] for m in (found.matrix, true)]
    off = np.linalg.norm(there[0] - there[1], axis=1)
    print(f"{name:14} mean {off.mean():.2f}  95 % {np.percentile(off, 95):.2f}  halves apart {found.disagreement_mm:.2f} mm", flush=True)


def main() -> None:
    inside = labels("sag").data > 0
    spots = CENTRE + np.random.default_rng(0).uniform(-12, 12, (500, 3))
    for seed in range(3):
        home = image("sag", noise=4, seed=10 + seed)
        for plane in ("cor", "ax"):
            got = register(home, image(plane, noise=4, seed=20 + seed, motion=MOTION), inside)
            told(f"phantom {plane} {seed}", spots, got, np.linalg.inv(MOTION))
    for folder in sys.argv[1:]:
        case = load_case(folder)
        motion = {k: np.array(v) for k, v in json.loads((Path(folder) / "motion.json").read_text()).items()}
        points = case.home.image.index_to_patient(np.argwhere(case.home.labels.data > 0)[::37])
        for view in case.views[1:]:
            true = np.linalg.inv(motion[SERIES[view.id]]) @ motion.get("sag", np.eye(4))
            told(f"{Path(folder).name} {SERIES[view.id]}", points, case.moved(view.id), true)


if __name__ == "__main__":
    main()
