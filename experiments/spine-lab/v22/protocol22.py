"""Independent, one-disc-at-a-time revisions of the immutable V21T assembly."""

import json
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi

from trasluz.core.hashing import sha256_bytes

HERE = Path(__file__).resolve().parent
V21 = HERE.parent / "v21"
sys.path.insert(0, str(V21))
import t
from assemble21 import assemble
from protocol21 import GROUPS, PLANES, SIZE, challenge

__all__ = ["GROUPS", "PLANES", "SIZE", "development", "review", "start"]
DISCS = GROUPS[1]


def start(obs):
    labels, _ = assemble(obs, t.steps)
    return labels


def development(seed, scenario="clean"):
    if seed not in (17, 101, 202):
        raise ValueError("Use development shapes only")
    obs, _ = challenge(seed, scenario)
    return obs, start(obs)


def review(obs, base, refine):
    """Lock every non-target label and all sampled planes after each decision."""
    current = base
    steps = []
    for key in DISCS:
        if key not in obs.keys:
            continue
        piece, notes = refine(obs, key, current)
        if piece.shape != SIZE or piece.dtype != np.bool_ or not isinstance(notes, dict):
            raise ValueError("Expected one boolean mask with an audit record")
        json.dumps(notes, allow_nan=False)
        before = current == key
        delta = piece ^ before
        if np.any(delta & obs.fixed) or np.any(piece & ~before & (current != 0)):
            raise ValueError(f"Disc {key} touched a lock")
        if np.any(delta) and ndi.label(piece)[1] != 1:
            raise ValueError(f"Disc {key} split or disappeared")
        candidate = current.copy()
        candidate[before] = 0
        candidate[piece] = key
        candidate.flags.writeable = False
        current = candidate
        steps.append(
            {
                "key": key,
                "added": int((piece & ~before).sum()),
                "removed": int((before & ~piece).sum()),
                "sha256": sha256_bytes(current.tobytes()),
                "decision": notes,
            }
        )
    return current, steps
