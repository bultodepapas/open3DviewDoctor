"""Test a separate, seed-level calibration on entirely new hidden-slice simulations.

Each score is the largest 90th-percentile standardized error over the five
nonempty signal families in a seed (nearest rank). The maximum of 12 scores
covers at least 12/13 under exchangeability with one new seed. This applies
only to the aggregate event and the simulated generator. The mesh and any
private image have no such interval guarantee.
"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cross_calibration as ranks
import cross_phantom
import fusion_bench
import numpy as np
from compare_gray import HERE

from trasluz.core.hashing import sha256_file

CALIBRATION = tuple(range(9651, 9663))
TEST = tuple(range(9751, 9763))
COUNT = 96


def intervals(predictions, truth):
    by_method = {m: (mu, sd, ok) for m, mu, sd, ok in predictions}
    mu, sd, ok = by_method["fusion"]
    old, _, valid = by_method["kriging"]
    if not np.array_equal(ok, valid):
        raise ValueError("Mismatched acceptance")
    # A large correction to the GP signals sensitivity to the curvature model.
    # Also retain the old parallel-versus-transverse disagreement term.
    _, _, gp_scale, missing = ranks.intervals(
        [(m, x, s, k) if m != "kriging" else (m, mu, sd, ok) for m, (x, s, k) in by_method.items()],
        truth,
    )
    return abs(mu[ok] - truth[ok]), sd[ok], np.hypot(gp_scale, (mu - old)[ok]), missing


def simulate(seed):
    cases = {}
    for case, views, points, normals, truth in cross_phantom.scenes(seed, COUNT):
        if case in cross_phantom.SIGNAL:
            cases[case] = intervals(fusion_bench.estimates(views, points, normals), truth)
    if set(cases) != set(cross_phantom.SIGNAL):
        raise ValueError("Missing condition")
    return cases


def sources():
    return {
        **fusion_bench.sources(),
        **{
            name: sha256_file(HERE / name)
            for name in ("cross_calibration.py", "fusion_calibration.py")
        },
    }


def run():
    code = sources()
    with ProcessPoolExecutor(max_workers=2) as pool:
        scores = list(map(ranks.score, pool.map(simulate, CALIBRATION)))
        multiplier = max(scores)
        rows = [
            ranks._row(seed, case, sample, multiplier)
            for seed, cases in zip(TEST, pool.map(simulate, TEST), strict=True)
            for case, sample in cases.items()
        ]
    if code != sources():
        raise ValueError("Algorithm changed")
    return {
        "code": code,
        "calibration": list(CALIBRATION),
        "seeds": list(TEST),
        "count": COUNT,
        "scores": scores,
        "multiplier": multiplier,
        "target": 0.9,
        "rows": rows,
    }


if __name__ == "__main__":
    data = run()
    with Path(sys.argv[1]).open("x") as stream:
        stream.write(json.dumps(data, indent=2, allow_nan=False) + "\n")
