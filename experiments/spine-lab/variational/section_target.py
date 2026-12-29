"""Synthetic contour coverage on acquired planes, from known truth to mesh."""

import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review.pack import sections

STEP_MM = 0.25


def _contour(values, axes):
    """Intersect the piecewise-linear field on a triangulated plane with zero."""
    inside = values < 0
    a, b = inside[:-1, :-1], inside[1:, 1:]
    i, j = np.nonzero((a != b) | (a != inside[:-1, 1:]) | (a != inside[1:, :-1]))
    # Split each mixed cell along its (0,0)–(1,1) diagonal, including saddle cells.
    cells = np.column_stack((i, j))[:, None] + [[0, 0], [1, 0], [1, 1], [0, 1]]
    tri = cells[:, [[0, 1, 2], [0, 2, 3]]].reshape(-1, 3, 2)
    val = values[tri[..., 0], tri[..., 1]]
    mask = val < 0
    row, col = np.nonzero(mask != np.roll(mask, -1, axis=1))
    next_col = (col + 1) % 3
    start, end = tri[row, col], tri[row, next_col]
    t = val[row, col] / (val[row, col] - val[row, next_col])
    points = (start + t[:, None] * (end - start)) @ axes.T
    # Two crossings per cut triangle. Drop single-point contacts at grid nodes.
    delta = points[1::2] - points[::2]
    length = np.linalg.norm(delta, axis=1)
    keep = length > 0
    mid = points[::2][keep] + 0.5 * delta[keep]
    offset = delta[keep] / np.sqrt(12)
    return np.concatenate((mid - offset, mid + offset)), np.tile(length[keep] / 2, 2)


def _nearest(points, lines):
    """Exact distance to segments. Include every midpoint that can beat the closest one."""
    start = lines[:, 0]
    delta = lines[:, 1] - start
    square = np.einsum("ij,ij->i", delta, delta)
    tree = cKDTree(start + 0.5 * delta)
    # Each point on an edge lies within half its length of its midpoint.
    radius = tree.query(points)[0] + 0.5 * np.sqrt(square.max())
    groups = tree.query_ball_point(points, radius, return_sorted=False)
    count = np.fromiter(map(len, groups), dtype=int, count=len(points))
    ids = np.concatenate(groups)
    diff = np.repeat(points, count, axis=0) - start[ids]
    edge = delta[ids]
    t = np.einsum("ij,ij->i", diff, edge) / square[ids]
    error = np.linalg.norm(diff - t.clip(0, 1)[:, None] * edge, axis=1)
    return np.minimum.reduceat(error, np.cumsum(count) - count)


@dataclass(frozen=True)
class _View:
    image: Volume
    reference: dict[int, tuple[np.ndarray, np.ndarray]]
    diameter: float

    def score(self, mesh):
        lines = dict(sections(mesh, self.image, np.eye(4)))
        total = length = 0.0
        for plane, (points, weights) in self.reference.items():
            length += weights.sum()
            if plane not in lines:
                total += self.diameter * weights.sum()
            else:
                # Both sets are relative to the same outer pixel corner on this plane.
                edges = (lines[plane] + 0.5) @ self.image.affine[:3, :2].T
                total += weights @ _nearest(points, edges)
        return total / length


def _view(image, field):
    extent = np.asarray(image.shape[:2])
    counts = np.ceil(extent * image.spacing[:2] / STEP_MM).astype(int)
    axes = image.affine[:3, :2] * (extent / counts)
    i, j = np.indices(counts + 1)
    grid = np.column_stack((i.ravel(), j.ravel())) @ axes.T
    origins = image.index_to_patient([[-0.5, -0.5, k] for k in range(image.shape[2])])
    points = (origins[:, None, :] + grid).reshape(-1, 3)
    values = np.asarray(field(points))
    if (
        values.shape != (len(points),)
        or values.dtype.kind not in "fiu"
        or not np.isfinite(values).all()
    ):
        raise ValueError("Expected one finite field value per grid point")
    reference = {}
    for plane, data in enumerate(values.astype(float, copy=False).reshape(-1, *i.shape)):
        samples, weights = _contour(data, axes)
        if len(samples):
            reference[plane] = samples, weights
    if not reference:
        raise ValueError("No visible truth contour in a synthetic view")
    u, v = (image.affine[:3, :2] * extent).T
    return _View(image, reference, max(np.linalg.norm(u + v), np.linalg.norm(u - v)))


@dataclass(frozen=True)
class Target:
    views: tuple[_View, ...]

    def score(self, mesh: TriangleMesh) -> float:
        result = float(np.mean([view.score(mesh) for view in self.views]))
        if not np.isfinite(result):
            raise ValueError("Non-finite contour error")
        return result


def prepare(images: Iterable[Volume], field: Callable[[np.ndarray], np.ndarray]) -> Target:
    """Build one reference for all candidates from geometry and a negative-inside field."""
    views = tuple(_view(image, field) for image in images)
    if not views:
        raise ValueError("Expected at least one view")
    return Target(views)


def score(
    mesh: TriangleMesh, images: Iterable[Volume], field: Callable[[np.ndarray], np.ndarray]
) -> float:
    """Mean in-plane distance in mm, weighted by truth arc length then equally by view.

    Slice axis is 2. A missing prediction on a truth-bearing plane costs the full
    field-of-view diameter. Planes without truth contribute no length. Sub-grid
    features and near-tangent contacts can be missed by the sampled reference.
    """
    return prepare(images, field).score(mesh)
