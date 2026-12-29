"""Withhold the first stack's central slice, even for the local fit, and score known positions."""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import cross_phantom
import cross_read
import numpy as np

SEEDS = tuple(range(8381, 8393))
COUNT = 128


def estimates(views, points, normals):
    # Erase the target plane before passing any image to the reader. Known
    # simulator noise and nominal range do not depend on this image.
    first = views[0]
    depth = first.image.patient_to_index(points)[:, 2]
    if not np.allclose(depth, 3):
        raise ValueError("Expected common hidden plane")
    pixels = first.image.data.copy()
    pixels[:, :, 3] = 0
    safe = replace(first, image=first.image.with_data(pixels))
    samples = cross_read.observe(
        (safe, *views[1:]), points, normals, np.zeros(len(points)), hide_primary=True
    )
    if samples[:, 0, 1].any():
        raise ValueError("Used hidden slice")
    primary = samples[:, 0, ::2]
    ok = (primary[:, :, 3] > 0).all(1) & (primary[:, 0, 4] == primary[:, 1, 4])
    yield "linear", primary[:, :, 2].mean(1), None, ok
    for key, s in (("cross", samples[:, 1:]), ("kriging", cross_read.screen(samples))):
        mu, sd = cross_read.predict(s)
        views_ok = (s[:, :, :, 3] > 0).any(2).sum(1)
        yield key, mu, sd, (views_ok >= 2) & (sd < 0.36)


def score(seed, n=COUNT):
    rows = []
    for case, views, points, normals, truth in cross_phantom.scenes(seed, n):
        preds = list(estimates(views, points, normals))
        common = np.logical_and.reduce([ok for *_, ok in preds])
        for method, mu, sd, ok in preds:
            err = None if truth is None else np.abs(mu - truth)
            rows.append(
                {
                    "seed": seed,
                    "case": case,
                    "method": method,
                    "accepted": int(ok.sum()),
                    "mae": float(err[ok].mean()) if truth is not None and ok.any() else None,
                    "common": int(common.sum()),
                    "paired_mae": float(err[common].mean())
                    if truth is not None and common.any()
                    else None,
                    "wrong": int((err[ok] > 0.5).sum()) if truth is not None else None,
                    "within": int((err[ok] <= 1.96 * sd[ok]).sum())
                    if truth is not None and sd is not None
                    else None,
                }
            )
    return rows


def run(seeds=SEEDS):
    with ProcessPoolExecutor(max_workers=3) as pool:
        return {
            "seeds": list(seeds),
            "count": COUNT,
            "rows": [row for group in pool.map(score, seeds) for row in group],
        }


if __name__ == "__main__":
    data = run()
    with Path(sys.argv[1]).open("x") as f:
        f.write(json.dumps(data, indent=2, allow_nan=False) + "\n")
