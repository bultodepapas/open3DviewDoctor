"""Finding where the body stood when a radiograph was taken, or saying that it cannot be told.

The model's bones are projected as if they were all equally dense. That picture has the outlines of
the bones and not their brightness, so it is compared with the radiograph by the direction and
strength of the edges only, after the radiograph's contrast has been evened out.

    1. on a coarse picture, for many turns of the body: the best place, by cross-correlation
    2. the best of them are refined on finer pictures, each on its own
    3. the result is accepted only if several starts end at the same pose, if no other place in the
       picture explains it nearly as well, and if the edges fit much better than they do by chance

A spine looks alike one vertebra further up. That is what the second condition is for: a pose that
is off by a level fits almost as well as the right one, and then the answer is "not determined".
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import fft, ndimage, optimize
from scipy.spatial.transform import Rotation
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkFiltersCore import vtkQuadricDecimation

from trasluz.mesh import TriangleMesh
from trasluz.mesh.polydata import to_polydata

from .project import View, thickness
from .radiograph import Radiograph, view_for
from .shapes import joined


@dataclass(frozen=True)
class Limits:
    """Chosen on simulated radiographs with a known pose (experiments/agent-modeller, README)."""

    #: How alike the edges must be: 0 none, 1 the same picture. Raised from 0.15 when a real chest
    #: film was accepted at 0.24, one vertebra away from where its provider puts it.
    likeness: float = 0.3
    #: The best other place may reach this share of the likeness.
    other_place: float = 0.85
    #: Refined starts must agree within this distance, measured in the picture.
    agree_mm: float = 3.0
    #: How many of the refined starts must agree.
    starts: int = 2


@dataclass(frozen=True)
class Pose:
    """A turn of the body about ``about`` and a shift, in LPS mm, before the standard machine."""

    turn_deg: np.ndarray
    shift_mm: np.ndarray
    about: np.ndarray

    @property
    def rotation(self) -> np.ndarray:
        return Rotation.from_euler("xyz", self.turn_deg, degrees=True).as_matrix()

    def place(self, points: np.ndarray) -> np.ndarray:
        return (points - self.about) @ self.rotation.T + self.about + self.shift_mm


@dataclass
class Found:
    pose: Pose | None
    view: View
    """The machine as it stands to the body in its own coordinates, for the best pose."""
    likeness: float
    other_place: float
    """The likeness of the best pose that puts the model somewhere else in the picture."""
    spread_mm: float
    """How far apart the refined starts ended, in the picture."""
    reasons: list[str] = field(default_factory=list)
    """Why the pose is not accepted. Empty: it is."""

    @property
    def accepted(self) -> bool:
        return not self.reasons


def _slopes(image: np.ndarray, blur: float) -> np.ndarray:
    return np.stack(
        [ndimage.gaussian_filter(image, blur, order=o) for o in ((1, 0), (0, 1))]
    ).astype(np.float32)


def evened(image: np.ndarray, reach: float) -> np.ndarray:
    """The radiograph with the same contrast everywhere: minus the local mean, over the local spread."""
    x = image.astype(np.float32)
    mean = ndimage.gaussian_filter(x, reach)
    spread = np.sqrt(np.maximum(ndimage.gaussian_filter(x**2, reach) - mean**2, 0))
    return (x - mean) / (spread + 0.1 * float(np.median(spread)) + 1e-6)


class _Level:
    """The comparison at one size of pixel."""

    def __init__(self, x: Radiograph, mesh: TriangleMesh, factor: int, name: str,
                 about: np.ndarray, blur: float):  # fmt: skip
        self.x = x.coarser(factor) if factor > 1 else x
        self.view = view_for(self.x, name, about)
        self.mesh, self.about, self.blur = mesh, about, blur
        self.edges = _slopes(evened(self.x.image, 20.0 / self.x.pixel_mm), blur)
        size = np.hypot(*self.edges)
        # One bright marker or the rim of the picture must not decide.
        self.edges = self.edges / np.maximum(size, 1e-9) * np.minimum(size, np.percentile(size, 97))
        self.square = (self.edges**2).sum(axis=0)

    def shadow(self, pose: Pose) -> np.ndarray:
        placed = TriangleMesh(pose.place(self.mesh.points), self.mesh.triangles)
        # A long way through bone is not proportionally brighter.
        return np.sqrt(thickness(placed, self.view)).astype(np.float32)

    def likeness(self, pose: Pose) -> float:
        try:
            made = _slopes(self.shadow(pose), self.blur)
        except ValueError:
            return -1.0
        size = np.hypot(*made)
        if not size.any():
            return -1.0
        near = size > 0.02 * size.max()
        top = float((made * self.edges).sum())
        # Only where the model has edges: what else is in the radiograph is not the model's fault.
        return top / float(np.sqrt((size**2).sum() * self.square[near].sum()) + 1e-9)

    def everywhere(self, pose: Pose) -> np.ndarray:
        """The likeness for every shift of the shadow within the picture."""
        made = _slopes(self.shadow(pose), self.blur)
        size = (made**2).sum(axis=0)
        if not size.any():
            return np.full(self.view.shape, -1.0)
        near = (size > 0.0004 * size.max()).astype(np.float32)
        shape = [fft.next_fast_len(2 * n) for n in self.view.shape]

        def over(a, b):
            f = fft.rfft2(a, shape) * np.conj(fft.rfft2(b, shape))
            return fft.fftshift(fft.irfft2(f, shape))

        top = sum(over(e, m) for e, m in zip(self.edges, made, strict=True))
        under = np.maximum(over(self.square, near), 1e-3 * self.square.sum())
        whole = top / np.sqrt(size.sum() * under)
        middle = [n // 2 for n in shape]
        return whole[tuple(slice(m - n // 2, m - n // 2 + n) for m, n in zip(middle, self.view.shape, strict=True))]


def _shift_for(level: _Level, pose: Pose, rows: float, columns: float, centre: np.ndarray) -> Pose:
    """The pose whose shadow lies that many pixels further down and to the right."""
    v = level.view
    share = v.project(pose.place(centre[None]))[1][0]
    move = (rows * v.per_row + columns * v.per_column) * share
    return Pose(pose.turn_deg, pose.shift_mm + move, pose.about)


def picture_distance(a: Pose, b: Pose, view: View, points: np.ndarray) -> float:
    """How far apart two poses put the model in the picture, in mm at the body."""
    p, share = view.project(a.place(points))
    q, _ = view.project(b.place(points))
    return float((np.linalg.norm(p - q, axis=1) * view.pixel_mm * share).mean())


def _refined(
    level: _Level, pose: Pose, size: tuple[float, float], tries: int
) -> tuple[float, Pose]:
    """The best pose near a start. The body's depth is searched in wider steps: it changes little."""
    ray = level.view.corner - level.view.source
    ray = ray / np.linalg.norm(ray)
    deep = np.abs(ray).argmax()
    scale = np.array([size[1]] * 3 + [size[0]] * 3)
    scale[3 + deep] = 6 * size[0]

    def of(x):
        v = x * scale
        return Pose(pose.turn_deg + v[:3], pose.shift_mm + v[3:], pose.about)

    def cost(x):
        return -level.likeness(of(x)) + 1e-4 * float((x[:3] ** 2).sum())

    start = np.zeros(6)
    simplex = np.vstack([start, np.eye(6)])
    done = optimize.minimize(
        cost, start, method="Nelder-Mead",
        options={"initial_simplex": simplex, "xatol": 0.05, "fatol": 1e-5, "maxfev": tries},
    )  # fmt: skip
    best = of(done.x)
    return level.likeness(best), best


def light(meshes: list[TriangleMesh], most: int) -> TriangleMesh:
    """All bones as one mesh with fewer triangles, for the search."""
    total = sum(len(m.triangles) for m in meshes)
    if total <= most:
        return joined(*meshes)
    out = []
    for m in meshes:
        tool = vtkQuadricDecimation()
        tool.SetInputData(to_polydata(m))
        tool.SetTargetReduction(1 - most / total)
        tool.Update()
        made = tool.GetOutput()
        faces = vtk_to_numpy(made.GetPolys().GetConnectivityArray()).reshape(-1, 3)
        out.append(TriangleMesh(vtk_to_numpy(made.GetPoints().GetData()).astype(float), faces))
    return joined(*out)


def find_pose(
    x: Radiograph,
    meshes: list[TriangleMesh],
    name: str,
    *,
    turns_deg: tuple[float, ...] = (-12, 0, 12),
    limits: Limits | None = None,
    keep: int = 6,
) -> Found:
    """Where the body stood. ``x`` upright, ``name`` its standard view (``radiograph.upright``)."""
    limits = limits or Limits()
    small, full = light(meshes, 20_000), light(meshes, 60_000)
    points = full.points
    about = (points.min(axis=0) + points.max(axis=0)) / 2
    some = points[:: max(len(points) // 500, 1)]
    factor = [max(round(mm / x.pixel_mm), 1) for mm in (4.0, 2.0, 1.0)]
    coarse = _Level(x, small, factor[0], name, about, 1.0)

    starts = []
    for a in turns_deg:
        for b in turns_deg:
            for c in turns_deg:
                turn = Pose(np.array([a, b, c], dtype=float), np.zeros(3), about)
                field_ = coarse.everywhere(turn)
                peak = (field_ == ndimage.maximum_filter(field_, size=7)).nonzero()
                order = np.argsort(-field_[peak])[:4]
                for n in order:
                    i, j = peak[0][n], peak[1][n]
                    rows, columns = i - field_.shape[0] // 2, j - field_.shape[1] // 2
                    starts.append((float(field_[i, j]), _shift_for(coarse, turn, rows, columns, about)))
    starts.sort(key=lambda s: -s[0])

    # The best start of each place in the picture, then the best turns of those places.
    places: list[list[tuple[float, Pose]]] = []
    for s in starts[:80]:
        for group in places:
            if picture_distance(group[0][1], s[1], coarse.view, some) < 14:
                group.append(s)
                break
        else:
            places.append([s])
    chosen = [s for group in places[:4] for s in group[: 3 if group is places[0] else 2]][: keep + 3]
    middle = _Level(x, small, factor[1], name, about, 1.0)
    done = [_refined(coarse, p, (4.0, 5.0), 250) for _, p in chosen]
    done.sort(key=lambda s: -s[0])
    # The best few, and the best of another place, or that one could never come close.
    far = [s for s in done[4:] if picture_distance(done[0][1], s[1], coarse.view, some) > 8.0]
    done = [_refined(middle, p, (2.0, 2.5), 250) for _, p in done[:4] + far[:1]]
    done.sort(key=lambda s: -s[0])
    fine = _Level(x, full, factor[2], name, about, 1.5)
    last = [_refined(fine, p, (1.0, 1.0), 200) for _, p in done[:2]]
    last.sort(key=lambda s: -s[0])
    best = last[0]

    near = [s for s in done if picture_distance(best[1], s[1], fine.view, some) <= 8.0]
    away = [s for s in done if picture_distance(best[1], s[1], fine.view, some) > 8.0]
    top = max(s[0] for s in done)
    other = max((s[0] for s in away), default=0.0) / max(top, 1e-9)
    same = [d for s in last + near if (d := picture_distance(best[1], s[1], fine.view, some)) <= 8.0]
    close = sum(d <= limits.agree_mm for d in same) - 1  # not counting the best itself
    reasons = []
    if best[0] < limits.likeness:
        reasons.append("edges_do_not_match")
    if other > limits.other_place:
        reasons.append("another_place_fits_as_well")
    if close + 1 < limits.starts:
        reasons.append("starts_do_not_agree")
    pose = best[1]
    machine = view_for(x, name, about)
    seen = machine.moved(pose.rotation, about, pose.shift_mm)
    return Found(pose, seen, best[0], other, float(np.median(same)) if same else np.inf, reasons)
