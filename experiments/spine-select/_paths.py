"""Where the code of the other experiments lies. Imported first by every module here; nothing is copied."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "experiments/spine-lab"
sys.path[:0] = [
    str(p)
    for p in (
        Path(__file__).resolve().parent,
        *(LAB / v for v in ("v10", "v9", "v7", "v6", "v5", "v4")),
        LAB,
        ROOT / "experiments/thick-slice",
        ROOT / "experiments/agent-modeller",
        ROOT / "studio",
    )
]
