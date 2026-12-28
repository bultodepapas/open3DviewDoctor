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
from trasluz.mesh.distance import Farthest, distance_to_surface, facing, farthest, surface_samples
from trasluz.prepare.holdout import chosen_reach

from .build import Built
from .case import Case
from .judge import MIN_SLICES, NEIGHBOURHOOD_EDGE, BySlice, Judge, mean_and_spread, read_slices

Role = Literal["built_from", "used", "judge"]
#: A judge is shown near its even slices; the verdict when a variant is kept comes from the odd ones.
SHOWN, HELD = 0, 1


@dataclass(frozen=True)
class Witness:
    """What one series says of one surface, over all the slices that were read. Two surfaces are
    compared with ``judge.compare`` on ``by_slice`` and not by their ``net``: they may reach
    different slices."""

    view: str
    role: Role
    slices: int
    length_mm: float
    """Of the cuts of the surface on those slices."""
    on_edge: float
    """Share of the cuts that lies on an edge of this series."""
    by_chance: float
    offset_mm: float | None
    net: float
    """``on_edge`` less ``by_chance``."""
    spread: float
    """How much ``net`` varies by itself: its standard error, from how much the slices differ."""
    by_slice: BySlice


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
    """95 % of the surface is nearer. A change of a small place does not show in it."""
    from_measured_farthest: Farthest | None
    """The place on this surface that is farthest from the measured one."""
    measured_farthest: Farthest | None
    """The place on the measured surface that is farthest from this one: what was taken away."""
    volume_change_pct: float | None

    def judges(self, held: bool = False) -> dict[str, Witness]:
        return {w.view: w for w in (self.held if held else self.witnesses) if w.role == "judge"}


#: A point of a surface counts as lying on a slice of the home series within this share of the
#: distance between two slices; and a normal as facing the next slice from this cosine on.
ON_SLICE, ACROSS = 0.25, 0.7
PARTS = ("on_slices", "between_slices", "facing_the_next_slice", "facing_within_the_slice")


def part_of(case: Case, part: str, mesh: TriangleMesh):
    """Which points of a surface belong to a part of it, by where the home series saw it.

    ``on_slices`` and ``between_slices`` split the surface by its distance to the nearest slice of
    the home series. ``facing_the_next_slice`` and ``facing_within_the_slice`` split it by its
    direction: a wall that faces the next slice (the flanks of a vertebra, for sagittal slices) is
    the part that no slice of the home series outlines.
    """
    home = case.home
    across = np.array(home.image.affine)[:3, home.axis]
    across = across / np.linalg.norm(across)

    def chosen(points: np.ndarray) -> np.ndarray:
        if part in ("on_slices", "between_slices"):
            height = home.image.patient_to_index(points)[:, home.axis]
            near = np.abs(height - np.rint(height)) <= ON_SLICE
            return near if part == "on_slices" else ~near
        steep = np.abs(facing(points, mesh) @ across) >= ACROSS
        return steep if part == "facing_the_next_slice" else ~steep

    if part not in PARTS:
        raise ValueError(part)
    return chosen


def witness(
    case: Case,
    view_id: str,
    mesh: TriangleMesh,
    role: Role,
    half: int | None = None,
    only=None,
    judge: Judge = NEIGHBOURHOOD_EDGE,
) -> Witness | None:
    """None: too few slices of that series cut the surface, or it did not register.

    ``half``: 0 or 1 reads only the even or the odd slices of that series, so that one half can be
    shown while a recipe is tuned and the other kept for the verdict.
    ``only``: a part of the surface, as ``part_of`` gives it.
    """
    found = case.moved(view_id)
    if not found.accepted:
        return None
    read = read_slices(case.view(view_id), mesh, found.matrix, judge, half=half, only=only)
    if len(read) < MIN_SLICES:
        return None
    rows = list(read.values())
    length = np.array([r.length_mm for r in rows])
    net, spread = mean_and_spread(np.array([r.net for r in rows]), length)
    offsets = [r.offset_mm for r in rows if r.offset_mm is not None]
    return Witness(
        view=view_id,
        role=role,
        slices=len(rows),
        length_mm=float(length.sum()),
        on_edge=float(np.average([r.here for r in rows], weights=length)),
        by_chance=float(np.average([r.aside for r in rows], weights=length)),
        offset_mm=float(np.median(offsets)) if offsets else None,
        net=net,
        spread=spread,
        by_slice=read,
    )


def apart(a: TriangleMesh, b: TriangleMesh, n: int = 6000) -> tuple[float, float]:
    rng = np.random.default_rng(0)
    out = []
    for one, other in ((a, b), (b, a)):
        points, area = surface_samples(one, 2.0)
        pick = rng.choice(len(points), min(n, len(points)), replace=False, p=area / area.sum())
        out.append(distance_to_surface(points[pick], other))
    return float(np.mean([d.mean() for d in out])), float(max(np.percentile(d, 95) for d in out))


def score(
    case: Case,
    built: Built,
    measured: dict[int, TriangleMesh] | None = None,
    judge: Judge = NEIGHBOURHOOD_EDGE,
) -> dict[int, Scores]:
    """``measured``: the pipeline's own surfaces, to say how far a candidate went from them."""
    out = {}
    for label, mesh in built.meshes.items():
        seen, held = [], []
        for view in case.views:
            role: Role = "built_from" if view.id == case.home.id else "used" if view.id in built.used else "judge"
            w = witness(case, view.id, mesh, role, SHOWN if role == "judge" else None, judge=judge)
            if w is not None:
                seen.append(w)
            # The slices of a helping series that it did not give are as good a judge as a series
            # that had no part at all.
            apart_from_it = role == "judge" or view.id in built.by_half
            if apart_from_it and (w := witness(case, view.id, mesh, "judge", HELD, judge=judge)) is not None:
                held.append(w)
        fill, hidden = built.fill.get(label), None
        if fill is not None and fill.hold_out is not None and fill.hold_out.error_mm:
            test = fill.hold_out
            alone = test.error_mm[f"{chosen_reach(test):g}"]
            hidden = test.other_series_error_mm if fill.other_series and test.other_series_error_mm else alone
        mean = p95 = volume = gone = lost = None
        if measured and label in measured and len(measured[label].triangles):
            mean, p95 = apart(mesh, measured[label])
            gone, lost = farthest(mesh, measured[label]), farthest(measured[label], mesh)
            volume = 100 * (signed_volume_mm3(mesh) / signed_volume_mm3(measured[label]) - 1)
        out[label] = Scores(
            label, len(mesh.triangles), built.fits_labels.get(label, False), tuple(seen), tuple(held), hidden, mean,
            p95, gone, lost, volume,
        )
    return out
