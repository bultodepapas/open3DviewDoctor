"""Bounded smoothing for the display mesh.

All boundaries of a label map are smoothed together, so neighbouring structures
keep the same shared surface. Two limits hold for every point, by construction:

- it moves at most ``max_displacement_mm`` in patient space;
- it stays within half a voxel of its start along each grid axis, so it never
  passes the centre of a neighbouring voxel.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.sparse import coo_matrix, diags_array


@dataclass(frozen=True)
class DisplayParameters:
    """``max_displacement_mm`` None means half of the largest voxel side.

    One iteration is a step towards the neighbours' mean (``relaxation``)
    followed by a step away (``-inflation``), which limits shrinkage (Taubin).
    """

    iterations: int = 20
    relaxation: float = 0.5
    inflation: float = 0.53
    max_displacement_mm: float | None = None

    def bound_mm(self, affine: np.ndarray) -> float:
        if self.max_displacement_mm is not None:
            return self.max_displacement_mm
        return float(np.linalg.norm(affine[:3, :3], axis=0).max() / 2)


def smooth_corners(
    corners: np.ndarray, quads: np.ndarray, affine: np.ndarray, parameters: DisplayParameters
) -> np.ndarray:
    """Smoothed positions in LPS mm of net corners given in index units."""
    linear = affine[:3, :3]
    bound = parameters.bound_mm(affine)
    start = corners @ linear.T
    average = _neighbour_mean(quads, len(corners))
    moved = start.copy()
    for _ in range(parameters.iterations):
        for step in (parameters.relaxation, -parameters.inflation):
            moved = moved + step * (average @ moved - moved)
        moved = start + _limit(moved - start, linear, bound)
    return moved + affine[:3, 3]


def _neighbour_mean(quads: np.ndarray, n: int):
    start, end = quads.ravel(), np.roll(quads, -1, axis=1).ravel()
    key = np.unique(np.minimum(start, end) * n + np.maximum(start, end))
    lo, hi = key // n, key % n
    links = coo_matrix(
        (np.ones(2 * len(key)), (np.concatenate([lo, hi]), np.concatenate([hi, lo]))), shape=(n, n)
    ).tocsr()
    return diags_array(1.0 / np.asarray(links.sum(axis=1)).ravel()) @ links


def _limit(displacement: np.ndarray, linear: np.ndarray, bound_mm: float) -> np.ndarray:
    in_voxels = np.clip(displacement @ np.linalg.inv(linear).T, -0.5, 0.5)
    d = in_voxels @ linear.T
    length = np.linalg.norm(d, axis=1, keepdims=True)
    # Shrinking towards the start keeps the point inside the half-voxel box.
    return d * np.minimum(1.0, bound_mm / np.maximum(length, 1e-12))
