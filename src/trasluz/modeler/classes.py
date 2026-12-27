"""What each point of a surface rests on: seen, between, or inferred. Decided by geometry alone.

    seen       on a slice that shows the structure, at its outline there (or at the edge of the
               image beside it), to within a pixel
    between    not on a slice, but no slice speaks against it: it lies between the outlines of its
               two neighbours, to within a pixel
    inferred   everything else: outside both outlines or deep inside both, past the ends of the
               scan, or on a slice that shows no outline there

A second series of the same body, with outlines of its own, can turn "between" into "seen" and
"inferred" into "between" or "seen". It can also object: a point on one of its slices that is far from
its outline is ``against`` it, and then the point is inferred, whatever the other series says.

How a surface was made does not enter. A surface of the pipeline is classed by the same rule as one
that was guided by a reference shape.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .evidence import Evidence

SEEN, BETWEEN, INFERRED = 0, 1, 2
NAMES = ("seen", "between", "inferred")
#: In pixels of the series: how exactly an outline on a slice is known, and a position across it.
TOLERANCE_PX = 1.0


@dataclass(frozen=True)
class Classes:
    of: np.ndarray
    """SEEN, BETWEEN or INFERRED per point."""
    against: np.ndarray
    """Whether a slice that passes through the point shows the outline more than a pixel away."""


def classify(
    points: np.ndarray, witnesses: Sequence[Evidence], edge_shift: np.ndarray | None = None
) -> Classes:
    """Class every point by the label maps of one or several series.

    ``edge_shift``: for the first series, how far the image's own edge lies outside the outline (see
    ``edges.edge_shift``). A point at that edge is seen as well.
    """
    of = np.full(len(points), INFERRED)
    against = np.zeros(len(points), dtype=bool)
    for n, e in enumerate(witnesses):
        mine, no = _by_one(points, e, edge_shift if n == 0 else None)
        of = np.minimum(of, mine)
        against |= no
    return Classes(np.where(against, INFERRED, of), against)


def _by_one(points, e: Evidence, edge_shift) -> tuple[np.ndarray, np.ndarray]:
    index = e.mask.patient_to_index(points)
    limit = TOLERANCE_PX * e.pixel_mm
    k = np.rint(index[:, 2])
    # As far across the slices as a position within them is known.
    on = np.abs(index[:, 2] - k) * e.mask.spacing[2] <= min(limit, 0.5 * e.mask.spacing[2]) + 1e-9
    first, last = e.scan_ends
    on &= (k >= first) & (k <= last)
    level = np.clip(k, 0, e.mask.shape[2] - 1).astype(int)
    shown = e.mask.data.any(axis=(0, 1))[level] & (k == level)
    d = np.abs(e._on(np.column_stack([index[:, :2], k]), k))
    near = d <= limit + 1e-9
    if edge_shift is not None:
        at = np.column_stack([index[:, :2], level])
        near |= np.abs(e._on(at, level) + e._sample(edge_shift, at)) <= limit
    added, removed = e.distance_to_evidence(points)
    free = np.maximum(added, removed) <= limit + 1e-9
    seen = on & shown & near
    of = np.where(seen, SEEN, np.where(free, BETWEEN, INFERRED))
    # Exactly on a slice nothing is free; half a pixel off it the outline of the next may count.
    close = np.abs(index[:, 2] - k) * e.mask.spacing[2] <= 0.25 * limit
    return of, close & (k >= first) & (k <= last) & ~near & ~free


def class_shares(points: np.ndarray, area: np.ndarray, *witnesses: Evidence) -> dict[str, float]:
    """Share of the surface in each class, in per cent, from places that stand for ``area`` each."""
    found = classify(points, witnesses)
    total = max(float(area.sum()), 1e-12)
    out = {f"{name}_pct": 100 * float(area[found.of == n].sum()) / total for n, name in enumerate(NAMES)}
    return out | {"against_pct": 100 * float(area[found.against].sum()) / total}
