"""What a script can say about a surface without knowing the truth.

The witnesses are the images. A series that had a part in a surface describes it; only a series
that had none (a *judge*) is evidence, because its noise is its own. All shares are compared with
the same surface pushed aside (``by_chance``): in a busy image some edge is always near.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

from trasluz.mesh import TriangleMesh, signed_volume_mm3
from trasluz.mesh.distance import distance_to_surface, surface_samples
from trasluz.prepare.holdout import chosen_reach
from trasluz.verify.image_edges import MIN_POINTS, edge_agreement, surface_points

from .build import Built
from .case import Case

Role = Literal["built_from", "used", "judge"]
FIFTHS = 5
#: A judge is shown near its even slices; the verdict when a variant is kept comes from the odd ones.
SHOWN, HELD = 0, 1


@dataclass(frozen=True)
class Witness:
    view: str
    role: Role
    points: int
    on_edge: float
    """Share of the surface that lies on an edge of this series, near its slices."""
    by_chance: float
    offset_mm: float
    net: float = 0.0
    """``on_edge`` less ``by_chance``."""
    spread: float | None = None
    """How much ``net`` differs between separate parts of the points (standard error of their
    mean). None: too few points to split."""


@dataclass(frozen=True)
class Scores:
    label: int
    triangles: int
    fits_labels: bool
    witnesses: tuple[Witness, ...]
    held: tuple[Witness, ...]
    """The judges again, near the slices that were not shown. For the verdict on what is kept."""
    between_slices_mm: float | None
    """Hidden slices of the home series, predicted from the others. It compares ways of filling
    the gaps for one kind of outline; it is not the accuracy of the model."""
    from_measured_mean_mm: float | None
    from_measured_p95_mm: float | None
    volume_change_pct: float | None

    def judges(self, held: bool = False) -> dict[str, Witness]:
        return {w.view: w for w in (self.held if held else self.witnesses) if w.role == "judge"}


#: A point of a surface counts as lying on a slice of the home series within this share of the
#: distance between two slices; and a normal as facing the next slice from this cosine on.
ON_SLICE, ACROSS = 0.25, 0.7
PARTS = ("on_slices", "between_slices", "facing_the_next_slice", "facing_within_the_slice")


def part_of(case: Case, part: str):
    """Which points of a surface belong to a part of it, by where the home series saw it.

    ``on_slices`` and ``between_slices`` split the surface by its distance to the nearest slice of
    the home series. ``facing_the_next_slice`` and ``facing_within_the_slice`` split it by its
    direction: a wall that faces the next slice (the flanks of a vertebra, for sagittal slices) is
    the part that no slice of the home series outlines.
    """
    home = case.home
    across = np.array(home.image.affine)[:3, home.axis]
    across = across / np.linalg.norm(across)

    def chosen(points: np.ndarray, normals: np.ndarray) -> np.ndarray:
        if part in ("on_slices", "between_slices"):
            height = home.image.patient_to_index(points)[:, home.axis]
            near = np.abs(height - np.rint(height)) <= ON_SLICE
            return near if part == "on_slices" else ~near
        facing = np.abs(normals @ across) >= ACROSS
        return facing if part == "facing_the_next_slice" else ~facing

    if part not in PARTS:
        raise ValueError(part)
    return chosen


def witness(
    case: Case, view_id: str, mesh: TriangleMesh, role: Role, half: int | None = None, only=None
) -> Witness | None:
    """None: too little of the surface lies near slices of that series, or it did not register.

    ``half``: 0 or 1 reads the surface only near the even or the odd slices of that series, so
    that one half can be shown while a recipe is tuned and the other kept for the verdict.
    ``only``: a part of the surface, as ``part_of`` gives it.
    """
    found = case.moved(view_id)
    if not found.accepted:
        return None
    points, normals = surface_points(mesh)
    if only is not None:
        keep = only(points, normals)
        points, normals = points[keep], normals[keep]
        if not len(points):
            return None
    m, view = found.matrix, case.view(view_id)
    points, normals = points @ m[:3, :3].T + m[:3, 3], normals @ m[:3, :3].T
    if half is not None:
        nearest = np.rint(view.image.patient_to_index(points)[:, view.axis]).astype(int)
        points, normals = points[nearest % 2 == half], normals[nearest % 2 == half]
    seen = edge_agreement(view.soft, points, normals, blurred=True)
    if seen is None:
        return None
    # The spread: the same number from separate parts of the points, each large enough to count.
    parts, k = [], int(min(FIFTHS, seen.points // (MIN_POINTS + MIN_POINTS // 4)))
    if k >= 2:
        for some in np.array_split(np.random.default_rng(0).permutation(len(points)), k):
            part = edge_agreement(view.soft, points[some], normals[some], blurred=True)
            if part is not None:
                parts.append(part.on_edge - part.displaced)
    spread = float(np.std(parts, ddof=1) / np.sqrt(len(parts))) if len(parts) >= 2 else None
    return Witness(
        view_id, role, seen.points, seen.on_edge, seen.displaced, seen.offset_mm, seen.on_edge - seen.displaced, spread
    )


def _apart(a: TriangleMesh, b: TriangleMesh, n: int = 6000) -> tuple[float, float]:
    rng = np.random.default_rng(0)
    out = []
    for one, other in ((a, b), (b, a)):
        points, area = surface_samples(one, 2.0)
        pick = rng.choice(len(points), min(n, len(points)), replace=False, p=area / area.sum())
        out.append(distance_to_surface(points[pick], other))
    return float(np.mean([d.mean() for d in out])), float(max(np.percentile(d, 95) for d in out))


def score(case: Case, built: Built, measured: dict[int, TriangleMesh] | None = None) -> dict[int, Scores]:
    """``measured``: the pipeline's own surfaces, to say how far a candidate went from them."""
    out = {}
    for label, mesh in built.meshes.items():
        seen, held = [], []
        for view in case.views:
            role: Role = "built_from" if view.id == case.home.id else "used" if view.id in built.used else "judge"
            w = witness(case, view.id, mesh, role, SHOWN if role == "judge" else None)
            if w is not None:
                seen.append(w)
            # The slices of a helping series that it did not give are as good a judge as a series
            # that had no part at all.
            apart = role == "judge" or view.id in built.by_half
            if apart and (w := witness(case, view.id, mesh, "judge", HELD)) is not None:
                held.append(w)
        fill, hidden = built.fill.get(label), None
        if fill is not None and fill.hold_out is not None and fill.hold_out.error_mm:
            test = fill.hold_out
            alone = test.error_mm[f"{chosen_reach(test):g}"]
            hidden = test.other_series_error_mm if fill.other_series and test.other_series_error_mm else alone
        mean = p95 = volume = None
        if measured and label in measured and len(measured[label].triangles):
            mean, p95 = _apart(mesh, measured[label])
            volume = 100 * (signed_volume_mm3(mesh) / signed_volume_mm3(measured[label]) - 1)
        out[label] = Scores(
            label, len(mesh.triangles), built.fits_labels.get(label, False), tuple(seen), tuple(held), hidden, mean,
            p95, volume,
        )
    return out
