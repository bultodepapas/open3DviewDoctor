"""Affines for phantom grids: anisotropic, oblique, gantry-tilted, either determinant sign."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def rotation_xyz(rx_deg: float, ry_deg: float, rz_deg: float) -> np.ndarray:
    """Rotation about LPS x, then y, then z. Always a proper rotation (determinant +1)."""
    x, y, z = np.radians([rx_deg, ry_deg, rz_deg])
    cx, sx, cy, sy, cz, sz = np.cos(x), np.sin(x), np.cos(y), np.sin(y), np.cos(z), np.sin(z)
    mx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    my = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    mz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return mz @ my @ mx


def make_grid(
    shape: Sequence[int],
    spacing: Sequence[float],
    *,
    centre: Sequence[float] = (0.0, 0.0, 0.0),
    direction: np.ndarray | None = None,
    reversed_axes: Sequence[int] = (),
    gantry_tilt_deg: float = 0.0,
) -> np.ndarray:
    """A 4x4 affine whose grid is centred on ``centre`` (LPS mm).

    ``reversed_axes`` lists index axes that run the other way through the patient.
    An odd number of them gives a legitimate negative-determinant grid: the
    affine says so, hence nothing is mirrored. ``gantry_tilt_deg`` shears each
    slice along j, as a tilted CT gantry does.
    """
    d = np.eye(3) if direction is None else np.array(direction, dtype=np.float64)
    linear = d * np.asarray(spacing, dtype=np.float64)
    for axis in reversed_axes:
        linear[:, axis] = -linear[:, axis]
    linear[:, 2] += d[:, 1] * spacing[2] * np.tan(np.radians(gantry_tilt_deg))
    affine = np.eye(4)
    affine[:3, :3] = linear
    affine[:3, 3] = np.asarray(centre) - linear @ ((np.asarray(shape) - 1) / 2.0)
    return affine
