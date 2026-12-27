"""One solid seen by three thick series, as a scanner would: sagittal, coronal and axial.

The solid is an ellipsoid with two bumps, defined by formulas in LPS millimetres. A voxel's value is
the share of it that is inside, averaged over its thickness; noise is added on request. Bumps are
narrower than the distance between slices, so one series alone can miss what another shows.
"""

from __future__ import annotations

import numpy as np

from trasluz.core.volume import Volume

CENTRE = np.array([3.0, -7.0, 11.0])
BODY = np.array([17.0, 14.0, 13.0])
#: Centre against CENTRE, and radius.
BUMPS = (((2.25, 14.0, 3.0), 4.0), ((-6.75, -4.0, 13.0), 4.0))
SPACING = {"sag": 0, "cor": 1, "ax": 2}


def inside(points: np.ndarray, bumps=BUMPS) -> np.ndarray:
    p = np.asarray(points) - CENTRE
    out = ((p / BODY) ** 2).sum(-1) <= 1
    for middle, radius in bumps:
        out |= ((p - middle) ** 2).sum(-1) <= radius**2
    return out


def grid(plane: str, pixel=0.6, interval=4.5, size=60.0) -> tuple[tuple[int, ...], np.ndarray]:
    """Slices are the last axis; the grid is centred on CENTRE, a slice in the middle."""
    axis = SPACING[plane]
    order = [a for a in range(3) if a != axis] + [axis]
    n = int(size / pixel)
    slices = 2 * int(size / 2 / interval) + 1
    affine = np.eye(4)
    affine[:3, :3] = np.eye(3)[:, order] * [pixel, pixel, interval]
    affine[:3, 3] = CENTRE - affine[:3, :3] @ ((np.array([n, n, slices]) - 1) / 2)
    return (n, n, slices), affine


def share(plane: str, motion=None, thickness=4.0, bumps=BUMPS, **size) -> Volume:
    """``motion``: LPS to LPS, from a point of this series to where the solid was defined."""
    shape, affine = grid(plane, **size)
    ijk = np.stack(np.meshgrid(*map(np.arange, shape), indexing="ij"), -1).astype(float)
    total = np.zeros(shape, np.float32)
    across = (np.arange(8) + 0.5) / 8 - 0.5
    inner = (-0.25, 0.25)
    motion = np.eye(4) if motion is None else motion
    for w in across * thickness / affine[:3, 2].__abs__().max():
        for u in inner:
            for v in inner:
                p = (ijk + [u, v, w]) @ affine[:3, :3].T + affine[:3, 3]
                total += inside(p @ motion[:3, :3].T + motion[:3, 3], bumps)
    return Volume(total / (len(across) * 4), affine)


def image(plane: str, noise=0.0, seed=0, **how) -> Volume:
    seen = share(plane, **how)
    grain = np.random.default_rng(seed).normal(0, noise, seen.shape) if noise else 0
    return seen.with_data((100 * seen.data + 50 + grain).astype(np.float32))


def labels(plane: str, motion=None, bumps=BUMPS, **size) -> Volume:
    """The solid at the voxel centres."""
    shape, affine = grid(plane, **size)
    ijk = np.stack(np.meshgrid(*map(np.arange, shape), indexing="ij"), -1).astype(float)
    p = ijk @ affine[:3, :3].T + affine[:3, 3]
    motion = np.eye(4) if motion is None else motion
    hit = inside(p @ motion[:3, :3].T + motion[:3, 3], bumps)
    return Volume(hit.astype(np.uint8), affine)


def coarse(volume: Volume, step=1.5) -> Volume:
    """Copied to a grid of ``step`` mm within the slices and back, by nearest neighbour."""
    axis = int(np.argmax(volume.spacing))
    data = volume.data
    for a in range(3):
        if a != axis:
            n, f = data.shape[a], step / volume.spacing[a]
            back = np.rint(np.rint(np.arange(n) / f) * f).astype(int)
            data = np.take(data, np.clip(back, 0, n - 1), axis=a)
    return volume.with_data(data)


def moved(shift, degrees=0.0) -> np.ndarray:
    """A turn about the first axis through CENTRE and a shift."""
    a = np.deg2rad(degrees)
    turn = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
    out = np.eye(4)
    out[:3, :3] = turn
    out[:3, 3] = CENTRE - turn @ CENTRE + shift
    return out
