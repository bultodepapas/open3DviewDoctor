"""Generated tapered, bent elliptical surfaces and independent thick-plane samples."""

import hashlib
import json
import platform
from pathlib import Path

import cord_fit
import elastic
import numpy as np
import scipy
from scipy.special import ndtr

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh

CASES = ("clean", "flat", "one_view", "opposed", "common_shift", "exact_prior")
SEEDS = range(98201, 98217)


def shape(z, phase):
    centre = (1.5 * np.sin(z / 9 + phase), 0.85 * np.cos(z / 7 - phase))
    taper = 1 - 0.26 * np.tanh(z / 8)
    return *centre, 4.1 * taper, 3.3 * taper


def shell(phase):
    angles = np.arange(32) * np.pi / 16
    z, theta = np.meshgrid(np.arange(-18, 19), angles, indexing="ij")
    x, y, a, b = shape(z, phase)
    offset = 0.48 * np.cos(2 * theta + phase) * np.cos(z / 7 + phase / 2)
    offset[abs(z) >= 15] = 0
    ix = np.arange(z.size).reshape(z.shape)
    iy = np.roll(ix, -1, axis=1)
    low, high = np.full(32, z.size), np.full(32, z.size + 1)
    faces = np.vstack(
        [
            np.stack(v, axis=-1).reshape(-1, 3)
            for v in (
                (ix[:-1], iy[:-1], ix[1:]),
                (iy[:-1], iy[1:], ix[1:]),
                (low, iy[0], ix[0]),
                (high, ix[-1], iy[-1]),
            )
        ]
    )

    def points(d):
        rim = np.stack((x + (a + d) * np.cos(theta), y + (b + d) * np.sin(theta), z), axis=-1)
        return np.vstack((rim.reshape(-1, 3), rim[[0, -1]].mean(1)))

    return TriangleMesh(points(offset), faces), points(0)


def acquire(seed, phase, case, i):
    # The three grids have independent noise and sample different planes.
    order = ((0, 1, 2), (1, 2, 0), (2, 0, 1))[i]
    pitch = (0.55, 0.55, 2.1 + 0.25 * i)
    size = np.array([16, 16, 24])[list(order)]
    dims = np.ceil(size / pitch).astype(int) * 2 + 1
    matrix = np.eye(4)
    matrix[:3, :3] = np.eye(3)[:, order] * pitch
    matrix[:3, 3] = -matrix[:3, :3] @ (dims // 2) + [0.07 * i, 0.14 * i, 0.09 * i]
    x, y, z = np.meshgrid(*[np.arange(n) - n // 2 for n in dims], indexing="ij", sparse=True)
    grid = [u * step for u, step in zip((x, y, z), pitch, strict=True)]
    x, y, z = [grid[order.index(j)] + v for j, v in enumerate([0.07 * i, 0.14 * i, 0.09 * i])]
    field = np.zeros(dims)
    for f in (np.arange(6) + 0.5) / 6 - 0.5:
        dx, dy, dz = f * matrix[:3, 2]
        cx, cy, a, b = shape(z + dz, phase)
        shift = 1.1 if case == "common_shift" else 0
        if case == "opposed":
            shift = (1.3, -1.3, 0)[i]
        radius = np.hypot((x + dx - cx - shift) / a, (y + dy - cy) / b)
        field += ndtr((1 - radius) * b / 0.38) / 6
    rng = np.random.default_rng([seed, i, 34])
    pixels = 90 + (65, -54, 75)[i] * field + rng.normal(0, 1.7, dims)
    if case == "flat" or (case == "one_view" and i != 0):
        pixels.fill(90)
    return elastic.Slab.prepare(Volume(pixels.astype("f"), matrix), pitch[-1])


def phantom(seed, case):
    if case not in CASES:
        raise ValueError("Unknown synthetic condition")
    phase = np.random.default_rng(seed).uniform(-np.pi, np.pi)
    mesh, truth = shell(phase)
    if case == "exact_prior":
        mesh = TriangleMesh(truth.copy(), mesh.triangles)
    return mesh, truth, [acquire(seed, phase, case, i) for i in range(3)]


def score(seed, case):
    mesh, truth, slabs = phantom(seed, case)
    proposal = cord_fit.fit(mesh, slabs[:2], np.zeros(len(truth), bool), slabs[2:])
    after = mesh.points + proposal.motion

    def error(p):
        return np.linalg.norm(p - truth, axis=1)

    e0, e1 = error(mesh.points), error(after)
    return [
        float(e0.mean()),
        float(e1.mean()),
        float(e0.max()),
        float(e1.max()),
        float(np.linalg.norm(proposal.motion, axis=1).max()),
    ]


def benchmark():
    data = {}
    for case in CASES:
        rows = np.array([score(s, case) for s in SEEDS])
        data[case] = {
            "prior": float(rows[:, 0].mean()),
            "refined": float(rows[:, 1].mean()),
            "mean_max_before": float(rows[:, 2].mean()),
            "mean_max_after": float(rows[:, 3].mean()),
            "better": int(np.sum(rows[:, 1] < rows[:, 0] - 1e-9)),
            "worse": int(np.sum(rows[:, 1] > rows[:, 0] + 1e-9)),
            "unchanged": int(np.sum(rows[:, 4] < 1e-9)),
        }
    return {
        "metric": "Synthetic mm, corresponding vertices of the shell proposal before export checks",
        "environment": [
            platform.machine(),
            platform.python_version(),
            np.__version__,
            scipy.__version__,
        ],
        "seeds": list(SEEDS),
        "sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), Path(cord_fit.__file__), Path(elastic.__file__))
        },
        "cases": data,
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2, allow_nan=False))
