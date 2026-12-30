"""Stress-test the paired crop check on simulated, partially averaged pixels."""

import hashlib
import json
import platform
from collections import Counter
from pathlib import Path

import numpy as np
import profile23
import scipy
from scipy.ndimage import map_coordinates
from scipy.special import ndtr

SEEDS = range(104301, 104397)
CASES = (
    "single",
    "tilted",
    "stripe",
    "step",
    "pair",
    "merged",
    "offset",
    "noise",
    "mixed",
    "alias",
)


def patch(seed, case, stack):
    rng = np.random.default_rng([seed, stack, 23])
    pitch = rng.uniform(0.39, 0.75, 2)
    uv = 16 + rng.uniform(-0.5, 0.5, 2)
    xy = (np.indices((32, 32))[::-1].reshape(2, -1).T + 0.5 - uv) * pitch
    theta = np.random.default_rng(seed).uniform(-np.pi, np.pi) + rng.normal(0, 0.12)
    normal = np.array([np.cos(theta), np.sin(theta)])
    scale = rng.uniform(0.59, 1.03)
    amplitude = rng.uniform(0.22, 0.42)
    centre = rng.normal(0, 0.13, 2)
    y = 0.72 + xy @ rng.normal(0, 0.009, 2) + rng.normal(0, rng.uniform(0.014, 0.042), len(xy))
    if case == "mixed":
        case = "stripe" if stack else "single"
    for delta in np.indices((3, 3)).reshape(2, -1).T - 1:
        pos = xy + delta * pitch / 3 - centre
        u = pos @ normal
        v = pos @ np.array([-normal[1], normal[0]])

        def blob(d, u=u, v=v):
            return np.exp(-0.5 * ((u - d) ** 2 + v**2) / scale**2)

        if case in ("single", "alias"):
            dark = blob(0)
        elif case == "tilted":
            dark = np.exp(-0.5 * (u**2 + v**2 / 2.25) / scale**2)
        elif case == "stripe":
            dark = np.exp(-0.5 * (u / scale) ** 2)
        elif case == "step":
            dark = ndtr((u + 0.45) / scale)
        elif case in ("pair", "merged"):
            h = scale * (1.17 if case == "pair" else 0.52)
            dark = 0.55 * blob(h) + 0.65 * blob(-h)
        elif case == "offset":
            dark = blob(0.95)
        elif case == "noise":
            dark = 0
        else:
            raise ValueError("Unknown case")
        y -= amplitude * dark / 9
    return np.rint(255 * np.clip(y.reshape(32, 32), 0, 1)).astype("u1"), uv, pitch


def ring(image, uv, pitch):
    """Reapply the original ring test to the same windowed pixels as the challenger."""
    angle = np.arange(16) * np.pi / 8
    offsets = np.stack([np.cos(angle), np.sin(angle)], axis=1)
    probes = np.vstack([np.zeros(2), 2.8 * offsets, 3.7 * offsets]) / pitch + uv - 0.5
    values = map_coordinates(image.astype(float) / 255, probes[:, ::-1].T, order=1)
    diff = values[1:].reshape(2, 16).mean(0) - values[0]
    return np.median(diff) > 0.055 and (diff > 0.035).sum() >= 10


def trial(seeds, symmetry=True):
    result = {}
    for case in CASES:
        counts = Counter()
        for seed in seeds:
            pair = [patch(seed, case, s) for s in range(2)]
            if not all(ring(*a) for a in pair):
                counts["ring_rejected"] += 1
                continue
            counts[profile23.verdict([profile23.assess(*a, symmetry=symmetry) for a in pair])] += 1
        result[case] = dict(counts)
    return result


if __name__ == "__main__":
    payload = {
        "scope": "Synthetic pairs. Alias has the same pixels as single and a different latent identity.",
        "seeds": [min(SEEDS), max(SEEDS)],
        "cases": trial(SEEDS),
        "without_symmetry": trial(SEEDS, False),
        "environment": [
            platform.machine(),
            platform.python_version(),
            np.__version__,
            scipy.__version__,
        ],
        "code_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), Path(profile23.__file__))
        },
    }
    print(json.dumps(payload, indent=2, allow_nan=False))
