"""Paired synthetic curves for guide refinement. Print the fixed holdout as JSON."""

import hashlib
import json
import platform
from functools import partial
from pathlib import Path

import numpy as np
import scipy
from scipy.ndimage import map_coordinates

CASES = ("signal", "competing", "parallel", "merged", "obstacle", "gap", "flat", "noise")
HOLDOUT = tuple(range(93201, 93233))
CHALLENGE = ("blurred_pair", "broad_single")
X = np.linspace(-12, 12, 97)
BAND = abs(X) <= 4


def scene(seed, case):
    """Same prior, latent curve and noise across stresses. Only the scorer sees truth."""
    if case not in CASES + CHALLENGE:
        raise ValueError("Unknown phantom")
    rng = np.random.default_rng([seed, 215])
    angle, phase = rng.uniform(0, 2 * np.pi, 2)
    normal = np.array([np.cos(angle), np.sin(angle)])
    tangent = np.array([-normal[1], normal[0]])
    offset = rng.uniform(0.6, 1.35)

    def curves(x):
        bend = 1.4 * np.sin(x / 5 + phase) - 0.36 * x
        base = bend[..., None] * tangent
        bump = np.cos(np.pi * np.clip(x / 24, -0.5, 0.5)) ** 2
        return base, base + (offset * bump)[..., None] * normal

    # Sample one finite, anisotropic grid. Querying a point twice cannot redraw the noise.
    x = np.arange(-18, 19)
    yz = np.arange(-24, 25) * 0.5
    base, target = curves(x)
    grid = np.stack(np.meshgrid(yz, yz, indexing="ij"), axis=-1)

    def tube(centres, width=0.70):
        d = grid - centres[:, None, None, :]
        return np.exp(-np.sum(d**2, axis=-1) / (2 * width**2))

    pixels = np.full((len(x), len(yz), len(yz)), 0.72)
    if case != "flat":
        pixels += rng.normal(0, 0.035, pixels.shape)
    if case in CHALLENGE:
        # Identical broad target, gain, bias and noise with and without a rival.
        width = rng.uniform(0.85, 1.20)
        strength = rng.uniform(0.23, 0.32)
        pixels += 0.04 * np.sin(grid[..., 1] / 3 + phase)
        pixels -= strength * tube(target, width)
        if case == "blurred_pair":
            separation = rng.uniform(0.20, 0.65)
            pixels -= rng.uniform(0.24, 0.38) * tube(base - separation * normal, width)
    elif case not in ("flat", "noise"):
        pixels -= 0.30 * tube(target)
    if case in ("competing", "obstacle"):
        pixels -= 0.48 * tube(base - 1.4 * normal) * (abs(x) <= 5)[:, None, None]
    if case == "parallel":
        pixels -= 0.48 * tube(base - 1.4 * normal)
    if case == "merged":
        pixels -= 0.36 * tube(base - 0.46 * normal)
    pixels = np.clip(pixels, 0, 1)

    def sample(xyz):
        p = np.asarray(xyz).reshape(-1, 3)
        q = p * [1, 2, 2] + [18, 24, 24]
        values = map_coordinates(pixels, q.T, order=1, cval=np.nan)
        if case == "gap":
            values[abs(p[:, 0]) <= 4] = np.nan
        return values.reshape(np.shape(xyz)[:-1])

    def clear(xyz):
        # Signed distance to a plane parallel to the entire prior.
        return np.asarray(xyz)[..., 1:] @ normal + (2.3 if case == "obstacle" else 12.0)

    base, target = curves(X)
    return np.c_[X, base], np.c_[X, target], sample, clear


def score(seed, case, refine):
    """Paired point error at fixed curve indices. A rejected proposal retains the prior."""
    prior, truth, sample, clear = scene(seed, case)
    candidate, diagnostics = refine(prior.copy(), sample, clear)
    failure = None
    if candidate.shape != prior.shape or not np.isfinite(candidate).all():
        failure = "invalid"
    elif np.any(clear(candidate) < 1.85):
        failure = "clearance"
    if failure:
        candidate = prior

    def error(p):
        return np.linalg.norm(p - truth, axis=1)

    before, after = error(prior), error(candidate)
    motion = np.linalg.norm(candidate - prior, axis=1)
    return {
        "seed": seed,
        "reason": diagnostics["reason"],
        "rejected": failure,
        "prior": float(before.mean()),
        "refined": float(after.mean()),
        "band_prior": float(before[BAND].mean()),
        "band_refined": float(after[BAND].mean()),
        "max_move": float(motion.max()),
        "band_max_move": float(motion[BAND].max()),
    }


def benchmark(guard=True):
    import nerve_path

    result = {}
    for case in CASES:
        solver = partial(nerve_path.refine, guard=guard, profile=False)
        rows = [score(seed, case, solver) for seed in HOLDOUT]
        result[case] = {
            "rows": rows,
            "mean": {
                name: float(np.mean([r[name] for r in rows]))
                for name in ("prior", "refined", "band_prior", "band_refined", "max_move")
            },
            "worse": sum(r["refined"] > r["prior"] + 1e-9 for r in rows),
            "band_worse": sum(r["band_refined"] > r["band_prior"] + 1e-9 for r in rows),
            "unchanged": sum(r["max_move"] <= 1e-9 for r in rows),
            "band_unchanged": sum(r["band_max_move"] <= 1e-9 for r in rows),
            "rejected": sum(r["rejected"] is not None for r in rows),
        }
    return {
        "scope": "Mean Euclidean error at fixed indices in synthetic mm. Rejections retain the prior.",
        "code_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), Path(nerve_path.__file__))
        },
        "environment": {
            "machine": platform.machine(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
        },
        "cases": result,
    }


if __name__ == "__main__":
    print(
        json.dumps({"initial": benchmark(False), "guarded": benchmark()}, allow_nan=False, indent=2)
    )
