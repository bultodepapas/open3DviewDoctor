"""Between-slice candidates compared in this experiment.

Every candidate takes the measured slices (rows, columns, slices) and returns ``n`` output
slices per measured slice (``n`` odd, the middle one is the measured slice itself).
None of them uses anything but the masks.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage


@dataclass(frozen=True)
class Rule:
    """``clamp``: limit of the signed distance in slice intervals; None is the classic form.

    With ``clamp`` None a structure absent from one slice tapers to its deepest point halfway.
    """

    clamp: float | None = None
    union_first: bool = False
    align: float | None = None  # longest sideways shift followed, in slice intervals
    cubic: bool = False


RULES = {
    "shape-classic": Rule(),
    "shape-c0.5": Rule(0.5),
    "shape-c1": Rule(1.0),
    "shape-c2": Rule(2.0),
    "shape-c0.5-union": Rule(0.5, union_first=True),
    "shape-c1-union": Rule(1.0, union_first=True),
    "shape-c0.5-align1": Rule(0.5, align=1.0),
    "shape-c1-align1": Rule(1.0, align=1.0),
    "shape-c1-align2": Rule(1.0, align=2.0),
    "shape-c0.5-cubic": Rule(0.5, cubic=True),
    "shape-c1-cubic": Rule(1.0, cubic=True),
    "shape-c0.75-cubic": Rule(0.75, cubic=True),
    "shape-c0.5-cubic-align1": Rule(0.5, align=1.0, cubic=True),
    "shape-c0.75-cubic-align1": Rule(0.75, align=1.0, cubic=True),
}


def nearest(slices: np.ndarray, n: int) -> np.ndarray:
    return np.repeat(slices, n, axis=2)


def linear(slices: np.ndarray, n: int) -> np.ndarray:
    """Linear interpolation of each label's 0/1 map, then the largest share wins."""
    labels = np.unique(slices)
    out = nearest(slices, n)
    for k, t, at in _steps(slices.shape[2], n):
        a, b = slices[:, :, k], slices[:, :, k + 1]
        share = np.stack([(1 - t) * (a == v) + t * (b == v) for v in labels])
        out[:, :, at] = labels[share.argmax(axis=0)]
    return out


def shape_based(slices: np.ndarray, n: int, pitch, gap: float, rule: Rule) -> np.ndarray:
    out = nearest(slices, n)
    last = slices.shape[2] - 1
    for k in range(last):
        a, b = slices[:, :, k], slices[:, :, k + 1]
        labels = [int(v) for v in np.union1d(a, b) if v]
        if not labels:
            continue
        steps = [(t, at) for kk, t, at in _steps(slices.shape[2], n) if kk == k]
        best = {at: np.zeros(a.shape) for _, at in steps}
        won = {at: np.zeros(a.shape, dtype=slices.dtype) for _, at in steps}
        if rule.union_first:
            whole = _fields(slices != 0, k, last, pitch, gap, rule, steps, (slice(None),) * 2)
            for _, at in steps:
                best[at] = np.full(a.shape, -np.inf)
        for v in labels:
            box = _box((a == v) | (b == v))
            for (_, at), phi in zip(
                steps, _fields(slices == v, k, last, pitch, gap, rule, steps, box), strict=True
            ):
                better = phi > best[at][box]
                best[at][box][better] = phi[better]
                won[at][box][better] = v
        for i, (_, at) in enumerate(steps):
            out[:, :, at] = np.where(whole[i] > 0, won[at], 0) if rule.union_first else won[at]
    return out


def _steps(count: int, n: int):
    """(lower slice, fraction towards the next one, output index)."""
    for k in range(count - 1):
        for m in range(1, n):
            yield k, m / n, k * n + n // 2 + m


def _box(mask: np.ndarray, margin: int = 12):
    where = [np.flatnonzero(mask.any(axis=1 - ax)) for ax in (0, 1)]
    return tuple(
        slice(max(w[0] - margin, 0), min(w[-1] + margin + 1, n))
        for w, n in zip(where, mask.shape, strict=True)
    )


def signed(mask: np.ndarray, pitch, limit: float | None) -> np.ndarray:
    """Distance to the outline, positive inside, half a pixel short of the opposite centre."""
    if not mask.any():
        return np.full(mask.shape, -np.inf if limit is None else -limit)
    if mask.all():
        return np.full(mask.shape, np.inf if limit is None else limit)
    half = min(pitch) / 2
    d = np.where(
        mask,
        ndimage.distance_transform_edt(mask, sampling=pitch) - half,
        half - ndimage.distance_transform_edt(~mask, sampling=pitch),
    )
    return d if limit is None else np.clip(d, -limit, limit)


def _fields(mask, k, last, pitch, gap, rule: Rule, steps, box):
    limit = None if rule.clamp is None else rule.clamp * gap

    def field(q):
        return signed(mask[:, :, q][box], pitch, limit)

    da, db = field(k), field(k + 1)
    if limit is None:  # taper: an empty slice is as far outside as the other is deep inside
        da = np.where(np.isinf(da), -np.max(db), da) if np.isinf(da).all() else da
        db = np.where(np.isinf(db), -np.max(da), db) if np.isinf(db).all() else db
    if rule.cubic:
        before = field(k - 1) if k else da
        after = field(k + 2) if k + 2 <= last else db
        out = [_catmull(before, da, db, after, t) for t, _ in steps]
    else:
        out = [(1 - t) * da + t * db for t, _ in steps]
    if rule.align:
        for ca, cb, shift in _pairs(mask[:, :, k][box], mask[:, :, k + 1][box], pitch, rule, gap):
            fa, fb = signed(ca, pitch, limit), signed(cb, pitch, limit)
            for i, (t, _) in enumerate(steps):
                pa = ndimage.shift(fa, t * shift, order=1, mode="nearest")
                pb = ndimage.shift(fb, -(1 - t) * shift, order=1, mode="nearest")
                out[i] = np.maximum(out[i], (1 - t) * pa + t * pb)
    return out


def _catmull(p0, p1, p2, p3, t):
    return 0.5 * (
        2 * p1
        + (p2 - p0) * t
        + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t**2
        + (3 * p1 - p0 - 3 * p2 + p3) * t**3
    )


def _pairs(a, b, pitch, rule: Rule, gap: float):
    """Parts of one structure that are each other's nearest part in the next slice."""
    la, na = ndimage.label(a, np.ones((3, 3)))
    lb, nb = ndimage.label(b, np.ones((3, 3)))
    if not na or not nb:
        return
    ca = np.array(ndimage.center_of_mass(a, la, range(1, na + 1)))
    cb = np.array(ndimage.center_of_mass(b, lb, range(1, nb + 1)))
    d = np.linalg.norm((ca[:, None] - cb[None]) * np.asarray(pitch), axis=2)
    for i in range(na):
        j = int(d[i].argmin())
        if int(d[:, j].argmin()) == i and d[i, j] <= rule.align * gap:
            yield la == i + 1, lb == j + 1, cb[j] - ca[i]
