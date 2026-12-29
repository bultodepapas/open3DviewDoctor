"""Post hoc detectability check for the synthetic tilted-layer test only.

The simulator pairs each observation with an identical noise and background
draw. Their difference exposes the exact mean signal. A real reader never
gets this input. No routine in the reconstruction imports this module.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import site_challenge
import twin_stress
from profile_fit import transition
from scipy.special import ndtr

POSITIONS = np.arange(-80, 81) * 0.03
WIDTHS = np.arange(3, 20) * 0.08


def mismatch(s, t, signal, half, positions=POSITIONS, widths=WIDTHS):
    """Squared whitened residual vs shift after profiling an affine plane and blur."""
    plane = np.stack((np.ones_like(s), s, t), axis=1)
    q = np.linalg.svd(plane, full_matrices=False)[0]
    h = transition(s[:, None, None] - positions[None, :, None], widths[None, None, :], half)
    basis = h.reshape(len(s), -1)
    basis -= q @ (q.T @ basis)
    y = signal - q @ (q.T @ signal)
    norm = (basis * basis).sum(0)
    gain = np.divide((y @ basis) ** 2, norm, out=np.zeros_like(norm), where=norm > 1.0e-10)
    return np.maximum(0, y @ y - gain.reshape(len(positions), -1).max(1))


def curve(view, blank, i):
    # Independent site i occupies slice i in both paired synthetic exposures.
    slab, points, normals = view
    image = slab.image
    q = image.patient_to_index(points[i : i + 1])[0]
    nx, ny, nz = normals[i] @ image.direction
    dx, dy = (
        (v - u) * p
        for v, u, p in zip(np.indices(image.shape[:2]), q[:2], image.spacing[:2], strict=True)
    )
    s = dx * nx + dy * ny + (i - q[2]) * image.spacing[2] * nz
    t = (dy * nx - dx * ny) / np.hypot(nx, ny)
    mask = ((np.abs(s) <= 3.6) & (np.abs(t) <= 2.1)) | (
        (np.abs(s) >= 3.8) & (np.abs(s) <= 5.2) & (np.abs(t) <= 1.65)
    )
    delta = (image.data[:, :, i] - blank[0].image.data[:, :, i]) / slab.noise
    return mismatch(s[mask], t[mask], delta[mask], abs(nz) * slab.thickness / 2)


def run(method):
    rows = []
    for seed in twin_stress.COHORTS["challenge"]:
        scenes = {
            k: (views, truth)
            for k, views, truth in site_challenge.scenes(seed)
            if k in ("layer", "blank")
        }
        views, truth = scenes["layer"]
        blanks = scenes["blank"][0]
        pooled, accepted, veto = twin_stress._read(views, method)
        for i in np.flatnonzero(accepted):
            errors = sum(curve(view, blank, i) for view, blank in zip(views, blanks, strict=True))
            idx = np.argmin(errors)
            distance = float(np.sqrt(errors[idx]))
            rows.append(
                {
                    "seed": seed,
                    "site": int(i),
                    "blocked": bool(veto[i]),
                    "wrong": bool(abs(pooled.shift[i] - truth[i]) > 0.5),
                    "separation": distance,
                    "ideal_error": float(ndtr(-distance / 2)),
                    "at_limit": bool(idx in (0, len(errors) - 1)),
                }
            )
    return {"method": method, "sites": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.method)
    with args.output.open("x") as stream:
        stream.write(json.dumps(result, indent=2, allow_nan=False) + "\n")
