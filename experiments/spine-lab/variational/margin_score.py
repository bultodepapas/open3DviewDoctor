"""Evaluate synthetic mesh contours on the original phantom slice planes."""

import sys
from collections.abc import Callable, Iterable
from pathlib import Path

import numpy as np

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review.pack import sections


def _view_error(mesh, image, field):
    segments = []
    for plane, lines in sections(mesh, image, np.eye(4)):
        ijk = np.empty((*lines.shape[:2], 3))
        ijk[..., :2] = lines
        ijk[..., 2] = plane
        segments.append(ijk)
    if not segments:
        raise ValueError("No visible contour in a synthetic view")

    ends = image.index_to_patient(np.concatenate(segments))
    delta = ends[:, 1] - ends[:, 0]
    lengths = np.linalg.norm(delta, axis=1)
    if not 0 < lengths.sum() < np.inf:
        raise ValueError("Invalid contour length")

    # Two-point Gauss quadrature on each clipped segment, batched across planes.
    mid = ends[:, 0] + 0.5 * delta
    offset = delta / np.sqrt(12)
    points = np.concatenate((mid - offset, mid + offset))
    values = np.asarray(field(points))
    if (
        values.shape != (len(points),)
        or values.dtype.kind not in "fiu"
        or not np.isfinite(values).all()
    ):
        raise ValueError("Expected one finite field value per contour sample")
    errors = np.abs(values.astype(float, copy=False)).reshape(2, -1).mean(axis=0)
    return np.average(errors, weights=lengths)


def score(
    mesh: TriangleMesh, images: Iterable[Volume], field: Callable[[np.ndarray], np.ndarray]
) -> float:
    """Mean absolute analytic field on visible sections, lower is better.

    Images supply only geometry, with axis 2 through the slices. Weight by physical
    contour length within a view and equally across views. This one-way error is
    approximate in mm when the phantom field is a first-order signed distance.
    """
    errors = [_view_error(mesh, image, field) for image in images]
    if not errors:
        raise ValueError("Expected at least one view")
    result = float(np.mean(errors))
    if not np.isfinite(result):
        raise ValueError("Non-finite contour error")
    return result
