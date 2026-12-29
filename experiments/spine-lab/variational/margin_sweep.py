"""Isolate two-view localization from graph smoothing on paired synthetic sites."""

import json
from pathlib import Path

import branches
import margins
import numpy as np
from elastic import Slab, agree
from margin_reader import read
from scipy.special import ndtr

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import Volume

HERE = Path(__file__).resolve().parent
COUNT = 512
SEED = 5031
NOISE = 4.0


def stack(n, rng, truth, view, site=None):
    # A different synthetic site per slice. Locations are in the slice's own frame.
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

    def observe(data, gain=1.0):
        if site is not None:
            # For the diagnostic plot, replay only the pixels in this site's fit or flanks.
            s = dist[:, :, site] + truth[site]
            t = (y[:, :, site] * normal[site, 0] - x[:, :, site] * normal[site, 1]) / p[site]
            use = ((abs(s) <= 3.6) & (abs(t) <= 2.1)) | (
                (abs(s) >= 3.8) & (abs(s) <= 5.2) & (abs(t) <= 1.65)
            )
            return np.column_stack((s[use], data[:, :, site][use])).round(5).tolist()
        image = Volume(data, frame)
        slab = Slab(image, thickness, float(np.ptp(data)), abs(gain) * NOISE)
        fixed = np.zeros(n, bool)
        fit = read(slab, points, normal, np.zeros(n), fixed)
        pair = branches.read(slab, points, normal, fixed).pair
        return fit, pair

    clean = profile(0.5)
    step = 10 * amplitude * clean
    yield "clean", observe(base + step)
    yield "invert", observe(480 - 1.75 * (base + step), -1.75)
    yield "blur", observe(base + 10 * amplitude * profile(1.10))
    for contrast in (5, 3, 2):
        yield f"snr{contrast}", observe(base + contrast * amplitude * clean)
    for offset in (-3, -2, -1, 1, 2, 3):
        rival = profile(0.5, offset)
        yield f"rival{offset:+}", observe(base + step - 16 * amplitude * rival)
    yield "ramp", observe(base)


def run(n=COUNT):
    rng = np.random.default_rng(SEED)
    truth = rng.uniform(-0.80, 0.80, n)
    stacks = [dict(stack(n, rng, truth, v)) for v in range(2)]
    summary = {}
    results = {}
    for case in stacks[0]:
        fits, pairs = (np.stack(values) for values in zip(*(s[case] for s in stacks), strict=True))
        votes, _ = margins.evidence(fits, "shrink")
        pooled = agree(votes)
        eligible = pooled.weight > 0
        accepted = eligible & ~pairs.any(0)
        results[case] = (accepted, pooled.shift[accepted])
        errors = np.abs(pooled.shift[accepted] - truth[accepted])
        row = {"pooled": int(eligible.sum()), "accepted": int(accepted.sum())}
        if case != "ramp" and errors.size:
            row["mae"] = float(errors.mean())
            row["q95"] = float(np.percentile(errors, 95))
            row["worse"] = int((errors > np.abs(truth[accepted])).sum())
        summary[case] = row
    a, b = results["clean"], results["invert"]
    if not np.array_equal(a[0], b[0]) or not np.allclose(a[1], b[1], rtol=0, atol=1e-7):
        raise ValueError("Contrast transformation affected this sweep")
    # Deliberately pick a failure to illustrate a limitation. Never change the rule here.
    fail, estimates = results["rival+1"]
    misses = np.flatnonzero(fail)[abs(estimates - truth[fail]) > 0.5]
    site = int(misses[0]) if misses.size else 0
    repeat = np.random.default_rng(SEED)
    np.testing.assert_array_equal(repeat.uniform(-0.80, 0.80, n), truth)
    frames = [dict(stack(n, repeat, truth, v, site)) for v in range(2)]
    for key, (mask, positions) in results.items():
        row = summary[key]
        row["dots"] = [frame[key] for frame in frames]
        row["estimate"] = float(positions[mask[:site].sum()]) if mask[site] else None
    return {
        "site": site,
        "target": float(truth[site]),
        "seed": SEED,
        "count": n,
        "code": {
            k: sha256_file(HERE / k)
            for k in (
                "margin_sweep.py",
                "margin_reader.py",
                "margins.py",
                "branches.py",
                "elastic.py",
            )
        },
        "cases": summary,
    }


if __name__ == "__main__":
    import sys

    content = json.dumps(run(), indent=2, allow_nan=False)
    with Path(sys.argv[1]).open("x") as out:
        out.write(content + "\n")
