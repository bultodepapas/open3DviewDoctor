"""Paired two-view synthetic localization for readers 12 and 13, before graph smoothing."""

import argparse
import json

import branches
import companion
import margin_reader
import margins
import numpy as np
import profile_fit
from elastic import Slab, agree
from scipy.special import ndtr

from trasluz.core.volume import Volume

SEEDS = (5031, 6401, 6402, 6403)
NOISE = 4.0


def _stack(rng, truth, view):
    # Preserve margin_sweep.stack's random draw order and quadrature. Each slice
    # is one independent site in this view's coordinates, with zero curvature.
    n = len(truth)
    spacing = np.array([0.55, 0.70, 3.2])
    thickness = 2.5
    z = rng.uniform(-0.60, 0.60, n)
    angle = rng.uniform(-np.pi, np.pi, n)
    p = np.sqrt(1 - z**2)
    normal = np.column_stack([p * np.cos(angle), p * np.sin(angle), z])
    centre = np.array([17, 14]) * spacing[:2] + rng.uniform(-0.5, 0.5, (n, 2)) * spacing[:2]
    dz = rng.uniform(-1, 1, n)
    points = np.column_stack([centre, spacing[2] * np.arange(n) - dz])
    x = np.arange(35)[:, None, None] * spacing[0] - centre[:, 0]
    y = np.arange(29)[None, :, None] * spacing[1] - centre[:, 1]
    dist = x * normal[:, 0] + y * normal[:, 1] + dz * z - truth
    base = 150 + 0.65 * x - 0.38 * y + rng.normal(0, NOISE, dist.shape)
    amplitude = (-1) ** view * NOISE
    frame = np.diag([*spacing, 1])

    def profile(width, shift=0):
        total = np.zeros_like(dist)
        for delta in ((np.arange(12) + 0.5) / 12 - 0.5) * thickness:
            total += ndtr((dist + delta * z - shift) / width)
        return total / 12

    def sample(data, gain=1.0):
        slab = Slab(Volume(data, frame), thickness, float(np.ptp(data)), gain * NOISE)
        return slab, points, normal

    clean = profile(0.5)
    step = 10 * amplitude * clean
    yield "clean", sample(base + step)
    yield "invert", sample(480 - 1.75 * (base + step), 1.75)
    yield "blur", sample(base + 10 * amplitude * profile(1.10))
    for contrast in (5, 3, 2):
        yield f"snr{contrast}", sample(base + contrast * amplitude * clean)
    for offset in (-3, -2, -1, -0.6, 0.6, 1, 2, 3):
        yield f"rival{offset:+}", sample(base + step - 16 * amplitude * profile(0.5, offset))
    yield "ramp", sample(base)


def _read(views, rule):
    n = len(views[0][1])
    curvature = np.zeros(n)
    fixed = np.zeros(n, bool)
    raw = np.stack([margin_reader.read(*view, curvature, fixed) for view in views])
    dual = np.stack([branches.read(*view, fixed).pair for view in views])
    old, _ = margins.evidence(raw, "shrink")
    # Keep the original pixels for refinement. Both views must pass the preliminary gate.
    _, use = margins.evidence(raw, "soft")
    refine_mask = use & (use.sum(0) >= 2) & ~fixed
    extra = np.stack(
        [
            profile_fit.refine(*view, curvature, fit, mask)
            for view, fit, mask in zip(views, raw, refine_mask, strict=True)
        ]
    )
    new, _, rival = companion.localize(raw, extra, rule)
    return {"12": (agree(old), dual.any(0)), "13": (agree(new), (dual | rival).any(0))}


def _summary(readers, truth):
    accepted = {key: (vote.weight > 0) & ~veto for key, (vote, veto) in readers.items()}
    common = accepted["12"] & accepted["13"]
    result = {"paired": int(common.sum())}
    for key, (vote, _) in readers.items():
        mask = accepted[key]
        # A ramp has no target. Only the acceptance counts have meaning there.
        error = None if truth is None else np.abs(vote.shift - truth)
        result[key] = {
            "pooled": int((vote.weight > 0).sum()),
            "accepted": int(mask.sum()),
            "wrong": int((error[mask] > 0.5).sum()) if error is not None else None,
            "mae": float(error[mask].mean()) if error is not None and mask.any() else None,
            "paired_mae": float(error[common].mean())
            if error is not None and common.any()
            else None,
        }
    return result


def run(method, seeds=SEEDS, n=512):
    """Return JSON-ready per-seed cases, with absolute errors in synthetic millimetres."""
    rule = companion.RULES[method]
    results = {}
    for seed in seeds:
        rng = np.random.default_rng(seed)
        truth = rng.uniform(-0.80, 0.80, n)
        cases = {}
        # Stream the exposures as pairs to avoid retaining every synthetic volume.
        for (case, first), (other, second) in zip(
            _stack(rng, truth, 0), _stack(rng, truth, 1), strict=True
        ):
            if case != other:
                raise ValueError("Unpaired synthetic cases")
            readers = _read((first, second), rule)
            cases[case] = _summary(readers, None if case == "ramp" else truth)
        results[str(seed)] = cases
    return {"method": method, "count": n, "seeds": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method", choices=companion.RULES)
    args = parser.parse_args()
    print(json.dumps(run(args.method), indent=2, allow_nan=False))
