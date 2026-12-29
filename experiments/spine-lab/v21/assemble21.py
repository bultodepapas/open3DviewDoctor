"""One-way handoff of read-only observations to a sequence of independent proposals."""

import json
import sys
from pathlib import Path

import numpy as np
import t
import u
import v
from protocol21 import GROUPS, HIDDEN, NAMES, SIZE
from scipy import ndimage as ndi

from trasluz.core.hashing import sha256_bytes

V20 = Path(__file__).resolve().parents[1] / "v20"
sys.path.insert(0, str(V20))
from p import _piece


def control(obs):
    """V20P's unchanged local rule extended to two new categories for comparison."""
    lateral = obs.xfill if obs.xfill is not None else obs.zfill
    boxes = ndi.find_objects(obs.known, max_label=27)
    locked = np.zeros(SIZE, dtype=bool)
    for index in (0, 1, 2, 3, 4, 5, 6):
        # A cartilage sheet borrows the disc prior, a tendon the thin path prior.
        weight = (0.42, 0.18, 0.18, 0.91, 0.91, 0.78, 0.5)[index]
        for key in GROUPS[index]:
            if key not in obs.keys:
                continue
            box = tuple(slice(max(0, b.start - 6), b.stop + 6) for b in boxes[key - 1])
            piece = np.zeros(SIZE, dtype=bool)
            piece[box] = _piece(
                key,
                weight,
                obs.zfill[box],
                lateral[box],
                obs.fixed[box],
                obs.known[box],
                obs.image[box],
                locked[box],
            )
            locked |= piece
            yield key, piece, {"weight": weight}


METHODS = {"p20": control, "t": t.steps, "u": u.steps, "v": v.steps}


def assemble(obs, method):
    """Enforce one distinct supported part per step and retain the audit trail."""
    out = np.zeros(SIZE, dtype=np.uint8)
    pending = set(obs.keys)
    steps = []
    for key, mask, notes in method(obs):
        if type(key) is not int or key not in pending:
            raise ValueError("Repeated or unsupported label")
        if mask.dtype != np.bool_ or mask.shape != SIZE or not isinstance(notes, dict):
            raise ValueError("Invalid part proposal")
        if np.any(mask & (out != 0)):
            raise ValueError(f"Overlap with a locked part at {key}")
        if np.any(mask & obs.fixed & (obs.known != key)) or np.any((obs.known == key) & ~mask):
            raise ValueError(f"Changed an observed plane at {key}")
        pending.remove(key)
        out[mask] = key
        steps.append({"key": key, "sha256": sha256_bytes(out.tobytes()), "decision": notes})
    if pending:
        raise ValueError(f"Unprocessed observed labels {sorted(pending)}")
    json.dumps(steps, allow_nan=False)
    out.flags.writeable = False
    return out, steps


def predictions(obs, pool):
    work = {arm: pool.submit(assemble, obs, method) for arm, method in METHODS.items()}
    return {arm: job.result() for arm, job in work.items()}


def score(arr, truth):
    wrong = (arr != truth) & HIDDEN
    # Count individual label omissions and additions with one pass over errors.
    counts = np.bincount(arr[wrong], minlength=28) + np.bincount(truth[wrong], minlength=28)
    return {
        "hidden": int(wrong.sum()),
        "whole": int((arr != truth).sum()),
        "part_xor": counts[1:].tolist(),
        "xor": {
            name: int(counts[list(keys)].sum()) for name, keys in zip(NAMES, GROUPS, strict=True)
        },
    }
