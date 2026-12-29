"""Paired two-view synthetic localization for readers 13 and 14, before graph smoothing."""

import argparse
import json
from pathlib import Path

import branches
import companion
import companion_stress
import margin_reader
import margins
import numpy as np
import profile_fit
import site_challenge
import twin
import twin_fit
from elastic import agree

COHORTS = {
    "replay": (6401, 6402, 6403),
    "fresh": (7511, 7512, 7513),
    "challenge": (7521, 7522, 7523),
}


def _original(seed, n):
    """Stream the previous experiment's exact draw order, noise and exposures."""
    rng = np.random.default_rng(seed)
    truth = rng.uniform(-0.80, 0.80, n)
    views = [companion_stress._stack(rng, truth, i) for i in range(2)]
    for (case, first), (other, second) in zip(*views, strict=True):
        if case != other:
            raise ValueError("Unpaired synthetic cases")
        yield case, (first, second), None if case == "ramp" else truth


def _read(views, method):
    n = len(views[0][1])
    curvature = np.zeros(n)
    fixed = np.zeros(n, bool)
    raw = np.stack([margin_reader.read(*view, curvature, fixed) for view in views])
    dual = np.stack([branches.read(*view, fixed).pair for view in views])
    _, use = margins.evidence(raw, "soft")
    refine_mask = use & (use.sum(0) >= 2) & ~fixed
    extra = np.stack(
        [
            profile_fit.refine(*view, curvature, fit, mask)
            for view, fit, mask in zip(views, raw, refine_mask, strict=True)
        ]
    )
    votes, _, rival = companion.localize(raw, extra, companion.RULES["smooth"])
    pooled = agree(votes)
    accepted = (pooled.weight > 0) & ~(dual | rival).any(0)
    test = np.stack(
        [
            twin_fit.inspect(*view, curvature, fit, accepted)
            for view, fit in zip(views, extra, strict=True)
        ]
    )
    veto = twin.lock(test, np.broadcast_to(accepted, raw.shape[:2]), method)
    if veto.shape != (n,) or veto.dtype != np.bool_:
        raise ValueError("Expected a Boolean veto for each site")
    return pooled, accepted, veto


def _summary(pooled, accepted, veto, truth):
    # Reader 14 can only withhold a location. Every retained shift is shared.
    paired = accepted & ~veto
    error = None if truth is None else np.abs(pooled.shift - truth)
    paired_mae = float(error[paired].mean()) if error is not None and paired.any() else None
    result = {"paired": int(paired.sum())}
    for key, mask in (("13", accepted), ("14", paired)):
        result[key] = {
            "pooled": int((pooled.weight > 0).sum()),
            "accepted": int(mask.sum()),
            "wrong": int((error[mask] > 0.5).sum()) if error is not None else None,
            "mae": float(error[mask].mean()) if error is not None and mask.any() else None,
            "paired_mae": paired_mae,
        }
    return result


def run(method, cohorts=COHORTS, n=512):
    """Keep matched replay, fresh draws and the separate acquisition family distinct."""
    generators = {"replay": _original, "fresh": _original, "challenge": site_challenge.scenes}
    results = {}
    for name, seeds in cohorts.items():
        cases = {}
        for seed in seeds:
            cases[str(seed)] = {
                case: _summary(*_read(views, method), truth)
                for case, views, truth in generators[name](seed, n)
            }
        results[name] = cases
    return {"method": method, "count": n, "cohorts": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method", choices=twin.RULES)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = run(args.method)
    with args.output.open("x") as stream:
        stream.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
