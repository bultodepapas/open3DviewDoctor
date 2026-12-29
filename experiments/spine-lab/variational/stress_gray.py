"""Post-selection stress test. Smooth random fields may look like repeatable steps."""

import csv
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
from benchmark_shell import acquisitions, shape
from elastic import agree
from gray_fit import Trial
from gray_phantom import distance, label_map, scenarios
from scipy.ndimage import gaussian_filter, map_coordinates
from shell_phantom import _VIEWS, _grid

SEEDS = tuple(range(731, 739))


def texture(seed, index):
    # Evaluate a continuous, approximately stationary random field on a fine grid.
    # Smoothing white noise by sigma = 0.75 gives a correlation length near 1.06 mm.
    raw = np.random.default_rng([seed, index, 917]).normal(size=(97, 97, 97))
    field = gaussian_filter(raw, 1.5)
    return (field - field.mean()) / field.std()


def controls(seed):
    shared = texture(seed, 0)
    cases = {key: [] for key in ("independent", "shared")}
    for index, (size, spacing, centre, _) in enumerate(_VIEWS):
        xyz, affine = _grid(size, spacing, centre)
        ijk = 2 * xyz.T + 48
        if ijk.min() < 0 or ijk.max() >= shared.shape[0] - 1:
            raise ValueError("Texture field too small")
        for key, field in zip(cases, (texture(seed, index + 1), shared), strict=True):
            samples = map_coordinates(field, ijk, order=1).reshape(size)
            cases[key].append(((120 + 4 * samples).astype("f"), affine))
    return cases


def long_lag(view):
    """Test a noise floor from robust differences at a longer physical lag."""
    data = view.image.data.astype(float)
    estimates = []
    for axis in (0, 1):
        lag = max(1, round(3 / view.image.spacing[axis]))
        planes = np.moveaxis(data, axis, 0)
        estimates.append(np.median(np.abs(planes[lag:] - planes[:-lag])))
    return replace(view, noise=max(view.noise, np.mean(estimates) / (np.sqrt(2) * 0.67449)))


def neighbours(edges, votes):
    """At least two adjacent vertices must agree with the target to within 0.35 mm."""
    ref = agree(votes)
    i, j = edges.nonzero()
    pairs = (ref.weight[i] > 0) & (ref.weight[j] > 0)
    pairs &= np.abs(ref.shift[i] - ref.shift[j]) <= 0.35
    return np.bincount(i[pairs], minlength=len(ref.weight)) >= 2


def run(seed):
    origin = shape(*label_map(seed))
    area = np.linalg.norm(origin.area_vectors(), axis=1)
    locked = np.zeros(len(origin.points), bool)
    benchmark = scenarios(seed)
    cases = {k: benchmark[k] for k in ("noise", "weak", "clean", "decoy")}
    for key, pairs in (cases | controls(seed)).items():
        views = list(acquisitions(pairs))
        base = Trial(origin, views, locked)
        previous = base.previous()
        lag = Trial(origin, [long_lag(v) for v in views], locked)
        for method, trial in (("A", base), ("lag", lag)):
            votes = trial.votes("A")
            keep = neighbours(trial.edges, votes)
            for guard in (False, True):
                trial.locked = ~keep if guard else locked
                delta, _, _ = trial.proposal("A", previous)
                points = previous.points + delta
                shift = np.linalg.norm(delta, axis=1)
                total = np.linalg.norm(points - origin.points, axis=1)
                residual = ""
                if key in ("clean", "weak", "decoy"):
                    field = distance(seed, points[origin.triangles].mean(1))
                    residual = float(np.average(np.abs(field), weights=area))
                yield {
                    "seed": seed,
                    "condition": key,
                    "method": method + ("+adjacent" if guard else ""),
                    "changed_vs_prior": float(np.mean(shift > 1e-6)),
                    "changed_vs_origin": float(np.mean(total > 1e-6)),
                    "peak_vs_prior": float(shift.max()),
                    "mae": residual,
                }


if __name__ == "__main__":
    with Path(sys.argv[1]).open("x") as file:
        writer = None
        for seed in SEEDS:
            for row in run(seed):
                if writer is None:
                    writer = csv.DictWriter(file, fieldnames=list(row), lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
            file.flush()
            print("Synthetic field", seed, flush=True)
