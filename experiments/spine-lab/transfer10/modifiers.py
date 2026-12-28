"""Apply the archived V9 Blender operator settings to newly segmented candidates."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v9"))
from modifiers9 import SETTINGS, seal, trials

from studio import checked

raw = {}
notes = {}
guide = json.loads(Path("guide.json").read_text())
digest = checked("baseline.npz")
with np.load("baseline.npz", allow_pickle=False) as source:
    for key, item in guide["parts"].items():
        if not item["target"]:
            continue
        notes[key] = {}
        for name, coords, stats in trials(key, source[key + "__v"], source[key + "__f"]):
            raw[key + "__" + name] = coords
            notes[key][name] = stats
        print(key, flush=True)
if not raw:
    raise ValueError("No supported structures")
with Path("modifiers.npz").open("xb") as f:
    np.savez_compressed(f, **raw)
with Path("modifiers.json").open("x") as f:
    json.dump(
        {
            "settings": SETTINGS,
            "baseline": digest,
            "output": seal(Path("modifiers.npz")),
            "summary": notes,
        },
        f,
    )
seal(Path("modifiers.json"))
