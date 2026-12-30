"""Paired numerical experiment. Generate with a separate 3D slab integrator."""

import hashlib
import json
import platform
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np
import profile23
import profile_trial
import projection24 as model
import scipy
from scipy.ndimage import gaussian_filter
from scipy.spatial.transform import Rotation

CASES = (
    "single",
    "tilted",
    "perpendicular",
    "merged",
    "merged_tilt",
    "close",
    "short_overlap",
    "separated",
    "stripe",
    "offset",
    "noise",
    "wrong_tangent",
    "correlated",
    "duplicate_shape",
)
SEEDS = range(117801, 117897)


def simulate(seed, case, section=0):
    if case not in CASES:
        raise ValueError("Unknown simulation")
    rng = np.random.default_rng([seed, 24])
    jitter = np.random.default_rng([seed, 25, section + 1])
    # The true cylinder runs along global z. The solver only gets an imperfect
    # prior. Equal shapes under identical noise are indistinguishable by design.
    sigma = rng.uniform(0.61, 0.98)
    phi = rng.uniform(0, 2 * np.pi)
    normal = np.array([np.cos(phi), np.sin(phi)])
    shift = rng.normal(0, 0.095, 2)
    error = rng.normal(0, 0.026, 2)
    direction = np.r_[error + jitter.normal(0, 0.012, 2), 1.0]
    if case == "wrong_tangent":
        direction[:2] += 0.65 * normal
    planes = []
    azimuth = rng.uniform(-np.pi, np.pi)
    for i in range(2):
        angle = rng.uniform(0.57, 0.91)
        if case in ("single", "merged", "duplicate_shape"):
            angle *= 0.12
        if case == "perpendicular":
            angle = np.pi / 4
        alpha = azimuth + i * (np.pi if case == "perpendicular" else 0.21)
        axes = Rotation.from_euler("zyz", [rng.uniform(-np.pi, np.pi), angle, alpha]).as_matrix().T
        centre = shift + jitter.normal(0, 0.047, 2)
        if case == "offset":
            centre += (-1) ** i * 0.34 * normal
        pitch = rng.uniform(0.39, 0.72, 2)
        uv = 12 + jitter.uniform(-0.5, 0.5, 2)
        thickness = rng.uniform(1.4, 3.65)
        xy = (np.indices((24, 24))[::-1].reshape(2, -1).T + 0.5 - uv) * pitch
        # Midpoint integration over a pixel prism. These 3x3x13 nodes differ
        # from the fitted model's 2x2x5 Gauss-Legendre nodes.
        delta = np.indices((3, 3, 13)).reshape(3, -1).T
        delta = (delta + 0.5) / [3, 3, 13] - 0.5
        delta *= np.r_[pitch, thickness]
        x, y = np.moveaxis(
            (xy @ axes[:2, :2])[:, None] + (delta @ axes[:, :2])[None] - centre, 2, 0
        )
        u = x * normal[0] + y * normal[1]
        v = -x * normal[1] + y * normal[0]
        if case in ("merged", "merged_tilt", "close", "separated") or (
            case == "short_overlap" and section == 0
        ):
            h = {"close": 0.28, "separated": 1.16}.get(case, 0.52) * sigma
            dark = 0.46 * np.exp(-0.5 * ((u - h) ** 2 + v**2) / sigma**2) + 0.54 * np.exp(
                -0.5 * ((u + h) ** 2 + v**2) / sigma**2
            )
        elif case == "stripe":
            dark = np.exp(-0.5 * u**2 / sigma**2)
        elif case == "noise":
            dark = np.zeros_like(u)
        else:
            dark = np.exp(-0.5 * (u**2 + v**2) / sigma**2)
        drift = xy @ jitter.normal(0, 0.009, 2)
        image = 0.73 + drift - rng.uniform(0.27, 0.40) * dark.mean(1)
        noise = jitter.normal(0, rng.uniform(0.014, 0.035), size=(24, 24))
        if case == "correlated":
            noise = gaussian_filter(noise, 0.82) * 2.75
        y = np.rint(255 * np.clip(image.reshape(24, 24) + noise, 0, 1)).astype("u1")
        planes.append(model.Plane(y, uv, pitch, axes, thickness))
    return planes, direction


def run(seeds, cases=CASES):
    result = {}
    for case in cases:
        row = Counter()
        for seed in seeds:
            pair, t = simulate(seed, case)
            patches = [(m.pixels, m.uv, m.pitch) for m in pair]
            if not all(profile_trial.ring(*p) for p in patches):
                row["ring_rejected"] += 1
                continue
            previous = profile23.verdict([profile23.assess(*p) for p in patches]) == "compact"
            # Same solver and same pixels, ignoring geometric tilt only.
            simple = [replace(p, axes=np.eye(3)) for p in pair]
            flat = model.evaluate(simple, [0.0, 0.0, 1.0])[0] == "compatible"
            local = model.evaluate(pair, t)
            one = (t, *local)
            status = model.consensus([one], 0)
            if status == "compatible":
                rows = [one]
                for side in (-1, 1):
                    neighbours, d = simulate(seed, case, side)
                    if not all(profile_trial.ring(m.pixels, m.uv, m.pitch) for m in neighbours):
                        break
                    rows.insert(0 if side == -1 else 2, (d, *model.evaluate(neighbours, d)))
                if len(rows) == 3:
                    status = model.consensus(rows, 1)
            row[status] += 1
            row["flat"] += int(flat)
            row["patterns23"] += int(previous)
            row["added"] += int(not previous and status == "compatible")
            row["lost"] += int(previous and status != "compatible")
            row["before_angular_veto"] += int(local[0] in ("compatible", "widening"))
            row["angular_only"] += int(local[0] == "compatible")
        result[case] = dict(row)
    return result


if __name__ == "__main__":
    report = {
        "seeds": [min(SEEDS), max(SEEDS)],
        "scope": "Paired synthetic pixel prisms. Counts for the same ring gate. No tissue labels.",
        "cases": run(SEEDS),
        "environment": [
            platform.machine(),
            platform.python_version(),
            np.__version__,
            scipy.__version__,
        ],
        "code_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in map(
                Path, (__file__, model.__file__, profile23.__file__, profile_trial.__file__)
            )
        },
    }
    print(json.dumps(report, allow_nan=False, indent=2))
