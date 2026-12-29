"""Seed-level calibration of hidden-slice intervals on synthetic surfaces.

For a fixed reader, scale and simulator, suppose the 12 calibration seeds
and one new seed give exchangeable vectors of five case results. A new
seed's score is strictly largest with probability at most 1/13 by symmetry,
including ties. Thus with marginal probability at least 12/13, each nonempty
case in that new seed has >=90% of its accepted offsets inside the intervals.
Empty cases place no demand on the multiplier. Sites need not be independent.

This does not promise conditional or individual-site coverage, simultaneous
success over all test seeds, or validity outside the simulator. The study is
exploratory because earlier errors motivated the choice of scale. Tuning on
the calibration seeds can invalidate the rank argument for a fixed rule.
"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cross_hidden
import cross_phantom
import numpy as np

CALIBRATION = cross_hidden.SEEDS
TEST = tuple(range(8751, 8763))
COUNT = cross_hidden.COUNT
FALLBACK = 0.75  # mm, fixed uncertainty contribution when either comparison is unavailable


def intervals(predictions, truth):
    """Use the GP acceptance mask for both intervals, with no additional veto."""
    by_method = {m: (mu, sd, ok) for m, mu, sd, ok in predictions}
    linear, _, bracket = by_method["linear"]
    cross, _, transverse = by_method["cross"]
    mu, sd, accepted = by_method["kriging"]
    paired = (bracket & transverse)[accepted]
    difference = np.full(len(paired), FALLBACK)
    difference[paired] = linear[accepted][paired] - cross[accepted][paired]
    error = np.abs(mu[accepted] - truth[accepted])
    sigma = sd[accepted]
    scale = np.hypot(sigma, difference)
    if (sigma <= 0).any() or not np.isfinite([error, sigma, scale]).all():
        raise ValueError("Invalid accepted site")
    return error, sigma, scale, int((~paired).sum())


def _simulate(seed):
    result = {}
    for case, views, points, normals, truth in cross_phantom.scenes(seed, COUNT):
        if case in cross_phantom.SIGNAL:
            predictions = cross_hidden.estimates(views, points, normals)
            result[case] = intervals(predictions, truth)
    if set(result) != set(cross_phantom.SIGNAL):
        raise ValueError("Missing signal case")
    return result


def score(cases):
    """Smallest nonnegative multiplier covering at least nine tenths per case."""
    worst = 0.0
    for error, _, scale, _ in cases.values():
        n = len(error)
        if n:
            rank = (9 * n + 9) // 10
            worst = max(worst, float(np.partition(error / scale, rank - 1)[rank - 1]))
    return worst


def _row(seed, case, sample, multiplier):
    error, sigma, scale, fallback = sample
    return {
        "seed": seed,
        "case": case,
        "accepted": len(error),
        "fallback": fallback,
        "raw_within": int(np.count_nonzero(error <= 1.96 * sigma)),
        # Compare on the score scale so floating-point round trips preserve ties.
        "calibrated_within": int(np.count_nonzero(error / scale <= multiplier)),
        "raw_width": float((1.96 * sigma).mean()) if len(error) else None,
        "calibrated_width": float((multiplier * scale).mean()) if len(error) else None,
    }


def run() -> dict:
    """Freeze the multiplier before generating any test seed. Widths are half-widths in mm."""
    with ProcessPoolExecutor(max_workers=2) as pool:
        scores = [score(cases) for cases in pool.map(_simulate, CALIBRATION)]
        multiplier = max(scores)
        rows = [
            _row(seed, case, sample, multiplier)
            for seed, cases in zip(TEST, pool.map(_simulate, TEST), strict=True)
            for case, sample in cases.items()
        ]
    return {
        "calibration": list(CALIBRATION),
        "seeds": list(TEST),
        "count": COUNT,
        "multiplier": multiplier,
        "scores": scores,
        "target": 0.9,
        "bound": len(scores) / (len(scores) + 1),
        "fallback": FALLBACK,
        "rows": rows,
    }


if __name__ == "__main__":
    output = Path(sys.argv[1])
    data = run()
    with output.open("x") as stream:
        stream.write(json.dumps(data, indent=2, allow_nan=False) + "\n")
