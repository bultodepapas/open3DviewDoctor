"""Paired image transitions at exact native sections of a bounded mesh edit.

These scores describe image agreement only. A strong transition can belong to
something else. Repeated crossings and nearby slices are correlated.
"""

from collections import defaultdict

import numpy as np

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh

_COLUMNS = ("parent", "edited", "control_minus", "control_plus")
_STEP = 1.6  # mm along one native pixel axis


def _sections(mesh, faces, volume):
    """Intersect touched facets with integer k, using half-open intervals at seams."""
    p = volume.patient_to_index(mesh.points)[faces].round(9)
    p = np.take_along_axis(p, p[:, :, 2].argsort(axis=1)[:, :, None], axis=1)
    low, high = np.ceil(p[:, [0, 2], 2]).clip(0, volume.shape[2]).astype(int).T
    for k in range(low.min(), high.max()):
        cut = (low <= k) & (k < high)
        a, b, c = p[cut].transpose(1, 0, 2)

        def at(x, y, k=k):
            w = (k - x[:, 2]) / (y[:, 2] - x[:, 2])
            return x[:, :2] + w[:, None] * (y[:, :2] - x[:, :2])

        first = (b[:, 2] > k)[:, None]
        u = at(a, c)
        v = at(np.where(first, a, b), np.where(first, b, c))
        yield k, cut, u.round(9), v.round(9)


def _crossings(mesh, faces, volume):
    """Record signed intersections along image rows and columns on each section."""
    points = mesh.points[faces]
    n = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    unit = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    projection = unit @ volume.direction[:, :2]
    lines = defaultdict(list)
    outside = np.zeros((volume.shape[2], 2), int)
    for k, cut, u, v in _sections(mesh, faces, volume):
        for axis in (0, 1):
            row = 1 - axis
            # A vertex on a line belongs only to the segment starting there.
            lo = np.ceil(np.minimum(u[:, row], v[:, row])).astype(int)
            hi = np.ceil(np.maximum(u[:, row], v[:, row])).astype(int)
            # Count unobservable rows without expanding off-image segments into pixels.
            width = volume.shape[row]
            outside[k, axis] = (hi - lo).sum()
            lo, hi = lo.clip(0, width), hi.clip(0, width)
            count = hi - lo
            outside[k, axis] -= count.sum()
            i = np.repeat(np.arange(len(count)), count)
            rows = lo[i] + np.arange(len(i)) - np.repeat(count.cumsum() - count, count)
            w = (rows - u[i, row]) / (v[i, row] - u[i, row])
            pos = u[i, axis] + w * (v[i, axis] - u[i, axis])
            for r, x, normal in zip(rows, pos, projection[cut, axis][i], strict=True):
                lines[k, axis, r].append((x, normal))
    return lines, outside


def _pairs(before, after, volume):
    """Reject missing or ambiguous crossings and count both in the denominator."""
    before, lost_before = before
    after, lost_after = after
    total = np.maximum(lost_before, lost_after).sum(axis=1)
    paired = defaultdict(list)
    spacing = volume.spacing
    for key in sorted(before.keys() | after.keys()):
        k, axis, row = key
        old, new = sorted(before[key]), sorted(after[key])
        if len(old) != len(new):
            total[k] += max(len(old), len(new))
            continue
        pitch = spacing[axis]
        for (a, n), (b, m) in zip(old, new, strict=True):
            motion = abs(a - b) * pitch
            if motion < 1e-6:
                continue
            total[k] += 1
            # Exclude tangencies, opposite crossings and large jumps.
            if min(abs(n), abs(m)) < 0.5 or n * m <= 0 or motion > 2.0:
                continue
            paired[k, axis].append((row, a, b))
    return total, paired


def _scores(image, pairs, pitch, scale):
    """Compare central absolute differences with the stronger adjacent difference."""
    row, old, new = np.asarray(pairs).T
    step = _STEP / pitch
    # Require both sets of control windows to fit even when the comparison is reversed.
    locations = np.column_stack((old, new, new - step, new + step, old - step, old + step))
    x = locations[:, :, None] + step * np.array([-1.5, -0.5, 0.5, 1.5])
    # Same complete profiles for all four options. Never pad or cross a slice.
    common = ((x >= 0) & (x <= len(image) - 1)).all(axis=(1, 2))
    x = x[common, :4]
    j = row[common, None, None].astype(int)
    i = np.floor(x).astype(int)
    f = x - i
    values = (1 - f) * image[i, j] + f * image[np.ceil(x).astype(int), j]
    left, centre, right = np.abs(np.diff(values, axis=2)).transpose(2, 0, 1)
    score = np.clip((centre - np.maximum(left, right)) / scale, 0, 1)
    return score[np.isfinite(score).all(axis=1)]


def _metrics(values=None):
    if values is None:
        return dict.fromkeys((*_COLUMNS, "delta"))
    return dict(zip(_COLUMNS, values.tolist(), strict=True), delta=float(values[1] - values[0]))


def review_planes(
    parent: TriangleMesh, edited: TriangleMesh, volume: Volume, *, thickness: float | None = None
) -> dict:
    """Score changed crossings on equally weighted, acquired axis-2 planes.

    Thickness only checks for non-overlapping acquisitions. No signal is
    interpolated between planes or extrapolated over a slab. Coverage refers
    to changed row/column crossings on acquired planes, not surface area.
    """
    if parent.points.shape != edited.points.shape or not np.array_equal(
        parent.triangles, edited.triangles
    ):
        raise ValueError("Expected matching mesh topology and vertex order")
    interval = 1 / np.linalg.norm(np.linalg.inv(volume.affine)[2, :3])
    if thickness is not None and not 0 < thickness <= interval + 1e-4:
        raise ValueError("Expected positive thickness and non-overlapping slabs")

    moved = np.linalg.norm(parent.points - edited.points, axis=1) >= 1e-6
    faces = parent.triangles[moved[parent.triangles].any(axis=1)]
    rows, means = [], []
    total = np.zeros(volume.shape[2], int)
    if len(faces):
        before = _crossings(parent, faces, volume)
        after = _crossings(edited, faces, volume)
        total, pairs = _pairs(before, after, volume)

    samples = 0
    for k in np.flatnonzero(total):
        image = np.asarray(volume.data[:, :, k], dtype=float)
        lo, hi = np.percentile(image, [1, 99]) if np.isfinite(image).all() else (0, 0)
        scores = []
        if np.isfinite([lo, hi]).all() and hi > lo:
            for axis, data in enumerate((image, image.T)):
                if pairs[k, axis]:
                    scores.extend(_scores(data, pairs[k, axis], volume.spacing[axis], hi - lo))
        count = len(scores)
        coverage = float(count / total[k])
        eligible = count >= 4 and coverage >= 0.5
        mean = np.mean(scores, axis=0) if eligible else None
        if eligible:
            means.append(mean)
            samples += count
        rows.append(dict(slice=int(k) + 1, samples=count, coverage=coverage, **_metrics(mean)))

    coverage = float(samples / max(1, total.sum()))
    reason = None
    if not len(faces):
        reason = "unchanged"
    elif len(means) < 2:
        reason = "insufficient_planes"
    elif coverage < 0.5:
        reason = "insufficient_coverage"
    elif np.max(means) <= 1e-12:
        reason = "no_local_transition"
    return {
        "status": "abstain" if reason else "ok",
        "reason": reason,
        "planes": len(means),
        "samples": samples,
        "coverage": coverage,
        "by_plane": rows,
        **_metrics(None if reason else np.mean(means, axis=0)),
    }
