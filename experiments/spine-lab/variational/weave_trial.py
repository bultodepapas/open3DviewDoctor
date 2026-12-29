"""Paired interpolation and withheld-slab trials on continuous synthetic fields."""

import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
from elastic import Slab
from scipy.special import ndtr
from weave import reconstruct

from trasluz.core.volume import Volume

CASES = ("smooth", "notch", "bands", "noise", "gain", "displaced")
METHODS = ("linear", "parallel", "weave")
METRICS = ("inserted_mae", "edge_mae", "hidden_mae")
DEV = (7481, 7482, 7483, 7484)
TEST = tuple(range(8481, 8493))
FACTOR = 3
MIDDLE = 4
THICKNESS = 2.4


def _field(case, centre, x, y, z):
    """A smooth bent ellipsoid, optionally cut from above or layered internally."""
    x, y, z = x - centre[0], y - centre[1], z - centre[2]
    u = x - 1.15 * np.sin(z / 3 + 0.15 * y)
    r = np.sqrt((u / 6.7) ** 2 + (y / 5.8) ** 2 + (z / 7.5) ** 2)
    fill = ndtr((1 - r) * 6 / 0.34)
    if case == "notch":
        fill *= 1 - ndtr((1.3 - abs(x + 0.18 * y)) / 0.26) * ndtr((z + 1.6) / 0.28)
    if case == "bands":
        fill *= 1 - 0.72 * ndtr((np.cos(1.60 * z + 0.4 * y - 0.2 * x) - 0.54) / 0.30)
    return 0.12 + (0.73 + 0.07 * np.sin(x / 4 + z / 5)) * fill


def _average(field, xyz, axis):
    """Sample the continuous field directly, independently of the discrete reconstructor."""
    depths = ((np.arange(12) + 0.5) / 12 - 0.5) * THICKNESS
    return sum(field(*(xyz + t * axis).T) for t in depths) / len(depths)


def _grid(orthogonal):
    affine = np.eye(4)
    affine[:3, :3] = np.diag([0.9, 0.9, 2.7])
    if orthogonal:
        affine[:3, :3] = [[0.9, 0, 0], [0, 0, 2.7], [0, -0.9, 0]]
    affine[:3, 3] = -affine[:3, :3] @ [12, 12, MIDDLE]
    return Volume(np.zeros((25, 25, 9)), affine)


def _points(grid):
    return grid.index_to_patient(np.indices(grid.shape).reshape(3, -1).T)


def scene(seed, case):
    """Return two noisy native stacks, latent truth and clean reference slab averages."""
    if case not in CASES:
        raise ValueError("Unknown synthetic case")
    rng = np.random.default_rng(seed)
    centre = rng.uniform(-1.2, 1.2, 3)

    def field(x, y, z):
        return _field(case, centre, x, y, z)

    reference, other = _grid(False), _grid(True)
    affine = reference.affine.copy()
    affine[:3, 2] /= FACTOR
    latent = Volume(np.zeros((25, 25, 25)), affine)
    truth = latent.with_data(field(*_points(latent).T).reshape(latent.shape))
    clean = _average(field, _points(reference), reference.direction[:, 2]).reshape(reference.shape)
    xyz = _points(other)
    if case == "displaced":
        xyz[:, 0] -= 1.35
    cross = _average(field, xyz, other.direction[:, 2]).reshape(other.shape)
    if case == "gain":
        cross = 0.72 * cross + 0.15
    noise = 0.085 if case == "noise" else 0.025

    def observe(grid, values):
        data = values + rng.normal(0, noise, grid.shape)
        return Slab(grid.with_data(data), THICKNESS, 1.0, noise)

    return observe(reference, clean), observe(other, cross), truth, clean


def _evaluate(seed, case):
    reference, other, truth, clean = scene(seed, case)
    # Masks are fixed by acquisition geometry and continuous truth, never by support.
    inserted = np.broadcast_to(np.arange(truth.shape[2]) % FACTOR != 0, truth.shape)
    gradient = np.linalg.norm(np.gradient(truth.data), axis=0)
    edge = inserted & (gradient >= 0.12)
    obscured = reference.image.data.copy()
    obscured[:, :, MIDDLE] = np.nan
    withheld = replace(reference, image=reference.image.with_data(obscured))
    rows = []
    for cross, methods in ((0.0, ("linear", "parallel")), (1.0, ("weave",))):
        full = reconstruct(reference, [other], factor=FACTOR, cross=cross)
        held = reconstruct(withheld, [other], factor=FACTOR, cross=cross, hidden=(MIDDLE,))
        if not np.allclose(full.affine, truth.affine) or not np.allclose(held.affine, truth.affine):
            raise ValueError("Reconstruction changed the latent grid")
        for method in methods:
            if method == "linear":
                estimate = full.linear
                plane = held.linear[:, :, MIDDLE * FACTOR]
            else:
                estimate = full.fused
                plane = held.prediction[:, :, MIDDLE]
            if estimate.shape != truth.shape or plane.shape != clean.shape[:2]:
                raise ValueError("Unexpected prediction shape")
            error = abs(estimate - truth.data)
            rows.append(
                {
                    "seed": seed,
                    "case": case,
                    "method": method,
                    "inserted_mae": float(error[inserted].mean()),
                    "edge_mae": float(error[edge].mean()),
                    "hidden_mae": float(abs(plane - clean[:, :, MIDDLE]).mean()),
                }
            )
    return rows


def run(seeds):
    return [row for seed in seeds for case in CASES for row in _evaluate(seed, case)]


if __name__ == "__main__":
    output = Path(sys.argv[1])
    rows = run(TEST)
    output.write_text(json.dumps({"seeds": TEST, "rows": rows}, indent=2, allow_nan=False) + "\n")
