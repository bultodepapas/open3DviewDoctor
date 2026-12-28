"""Does a ranking of two surfaces survive what the registration does not know?

A judging series was laid over the home series by a registration that has an error of its own. A
gain that a shift or a small turn of that size undoes says how the series lay, not which surface is
better. The same comparison is therefore repeated with the surfaces moved together, and with the
cuts a quarter of the slice's thickness above and below its middle.

The other depths read the same picture again. They show how much the answer hangs on where in the
slice the tissue is thought to be; they are a sensitivity of the cut and never a second witness.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
from scipy.spatial.transform import Rotation

from trasluz.mesh import TriangleMesh

from .case import Case
from .judge import NEIGHBOURHOOD_EDGE, Judge, compare, read_slices

#: The two halves of a registration share its images and so part of its error: that they agree does
#: not prove it right. In eight registrations whose true movement was known, seven placed 95 % of the
#: structure within 0.29 to 0.41 mm, while their halves differed by only 0.09 to 0.20 mm; the eighth
#: was 0.90 mm off with halves 0.30 mm apart (docs/bench.md). Nothing smaller than this is assumed.
FLOOR_MM = 0.4
#: Where in the slice the surfaces are cut, in shares of its thickness from the middle.
DEPTHS = (-0.25, 0.25)


@dataclass(frozen=True)
class Stress:
    view: str
    size_mm: float
    """How far the surfaces were shifted; and the turns move their far ends by as much."""
    size_from: Literal["registration", "floor"]
    depth_mm: float
    difference: float
    """As it was, before any change."""
    by_pose: dict[str, float | None]
    """The difference under every shift and turn. None: too few slices were left to compare."""
    by_depth: dict[str, float | None]
    """The same at other depths of the slice: a sensitivity of the cut, not a second witness."""

    @property
    def undone_by(self) -> tuple[str, ...]:
        """Where the ranking turns round, or cannot be told any more."""
        sign = np.sign(self.difference)
        return tuple(k for k, d in {**self.by_pose, **self.by_depth}.items() if d is None or d * sign <= 0)

    @property
    def flips(self) -> bool:
        return bool(self.undone_by)

    def lowest(self) -> float | None:
        """The smallest difference found, counted in the direction of the ranking."""
        found = [d * np.sign(self.difference) for d in (*self.by_pose.values(), *self.by_depth.values()) if d is not None]
        return float(min(found)) if found else None


def poses(points: np.ndarray, size_mm: float, axes: np.ndarray) -> dict[str, np.ndarray]:
    """Shifts of ``size_mm`` along each axis and turns about it, both ways, as 4x4 matrices.

    ``points``: of the surfaces, in the millimetres of the judging series. ``axes``: its unit axes
    as columns, the slice normal last. A turn goes through the middle of the points and moves those
    far from its axis (95th percentile) by ``size_mm``.
    """
    middle, out = (points.min(0) + points.max(0)) / 2, {}
    for name, axis in zip(("rows", "columns", "normal"), axes.T, strict=True):
        away = np.linalg.norm(np.cross(points - middle, axis), axis=1)
        angle = size_mm / max(float(np.percentile(away, 95)), 1e-6)
        for sign, way in ((1, "+"), (-1, "-")):
            shift = np.eye(4)
            shift[:3, 3] = sign * size_mm * axis
            out[f"shift_{name}{way}"] = shift
            turn = np.eye(4)
            turn[:3, :3] = Rotation.from_rotvec(sign * angle * axis).as_matrix()
            turn[:3, 3] = middle - turn[:3, :3] @ middle
            out[f"turn_{name}{way}"] = turn
    return out


def stress(
    case: Case,
    view_id: str,
    mine: TriangleMesh,
    other: TriangleMesh,
    half: int | None = None,
    judge: Judge = NEIGHBOURHOOD_EDGE,
) -> Stress | None:
    """Two surfaces before one judge, again and again under small changes. None: no comparison."""
    view, found = case.view(view_id), case.moved(view_id)
    if not found.accepted:
        return None

    def difference(change: np.ndarray, height: float = 0.0) -> float | None:
        a, b = (read_slices(view, m, change @ found.matrix, judge, half=half, height=height) for m in (mine, other))
        got = compare(a, b, judge.margin)
        return None if got is None or got.spread is None else got.difference

    plain = difference(np.eye(4))
    if plain is None:
        return None
    size = max(FLOOR_MM, found.disagreement_mm)
    m = found.matrix
    points = np.concatenate([mine.points, other.points]) @ m[:3, :3].T + m[:3, 3]
    flat = [a for a in range(3) if a != view.axis]
    axes = view.image.direction[:, [*flat, view.axis]]
    # Heights are counted in slice intervals; a slice can be thinner than that, or thicker.
    share = view.thickness / view.interval_mm
    return Stress(
        view=view_id,
        size_mm=size,
        size_from="registration" if found.disagreement_mm > FLOOR_MM else "floor",
        depth_mm=max(DEPTHS) * view.thickness,
        difference=plain,
        by_pose={name: difference(change) for name, change in poses(points, size, axes).items()},
        by_depth={f"depth_{d:+g}": difference(np.eye(4), d * share) for d in DEPTHS},
    )
