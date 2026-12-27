"""The ready pictures: reviewed templates that take ids and numbers and nothing free.

    slice_look       the model's contour on one original slice
    montage          the same for several slices, small
    simulated_look   the slice, and the same slice of the model alone, side by side
    surface_look     the model from a standard side, before and after a change
    shadow_look      the model's outlines on a radiograph, or on the projection of a CT

Every one can be drawn without the scan (``scan=False``): the contours stay where they are, on
black, with the outline of the label map as the thing to compare with.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from scipy import ndimage
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.vtkFiltersCore import vtkFlyingEdges2D, vtkStripper

from trasluz.mesh import TriangleMesh

from . import picture as p
from .edges import by_chance, edges_near, numbers
from .project import View, nearest, standard_view, thickness
from .section import Rim, contours, filled, outline_distance, resampled, rim, simulated
from .shapes import joined
from .study import Series

#: Longest side of a single picture, in pixels. Providers scale down what is larger.
SIDE = 768
#: How far from the model's contour the image's edge is looked for.
REACH_MM = 3.0


@dataclass(frozen=True)
class Part:
    """One surface to draw. ``id`` is the neutral id that the tools use."""

    id: str
    mesh: TriangleMesh
    colour: tuple[int, int, int] = p.FRESH
    before: TriangleMesh | None = None


def _box(spots: np.ndarray, shape, pitch, margin_mm: float) -> tuple[slice, slice]:
    low = np.maximum(np.floor(spots.min(axis=0) - margin_mm / pitch), 0).astype(int)
    high = np.minimum(np.ceil(spots.max(axis=0) + margin_mm / pitch) + 1, shape).astype(int)
    return slice(int(low[0]), int(high[0])), slice(int(low[1]), int(high[1]))


def _near(spots: np.ndarray, shape, pitch, margin_mm: float) -> np.ndarray:
    mask = np.ones(shape, dtype=bool)
    at = np.clip(np.rint(spots).astype(int), 0, np.array(shape) - 1)
    mask[tuple(at.T)] = False
    return ndimage.distance_transform_edt(mask, sampling=pitch) <= margin_mm


def _upright(plane) -> tuple[np.ndarray, bool, bool, bool]:
    """How to turn a slice for display: (axes swapped, rows flipped, columns flipped).

    Rows run from head to foot, or from front to back in an axial slice. Columns run to the
    patient's left, or from front to back in a sagittal one: as such pictures are usually read.
    """
    way = plane.to_mm[:3, :2] / plane.pitch
    axial = abs(np.cross(way[:, 0], way[:, 1])[2]) > 0.7
    down = np.array([0, 1.0, 0]) if axial else np.array([0, 0, -1.0])
    swap = abs(way[:, 1] @ down) > abs(way[:, 0] @ down)
    row, column = (way[:, 1], way[:, 0]) if swap else (way[:, 0], way[:, 1])
    left = np.array([1.0, 0, 0])
    across = left if abs(column @ left) > 0.5 else np.array([0, 1.0, 0])
    return np.column_stack([row, column]), swap, bool(row @ down < 0), bool(column @ across < 0)


class _Slice:
    """A slice turned upright. All positions go through ``turn``."""

    def __init__(self, plane):
        ways, self.swap, self.flip_rows, self.flip_columns = _upright(plane)
        self.plane = plane
        self.image = self.array(plane.image)
        self.pitch = plane.pitch[::-1] if self.swap else plane.pitch
        ways = ways * [-1 if self.flip_rows else 1, -1 if self.flip_columns else 1]
        view = View(np.zeros(3), np.ones(3), ways[:, 1], ways[:, 0], (1, 1))
        self.sides = view.sides()

    def array(self, a: np.ndarray) -> np.ndarray:
        a = a.T if self.swap else a
        a = a[::-1] if self.flip_rows else a
        return a[:, ::-1] if self.flip_columns else a

    def turn(self, spots: np.ndarray) -> np.ndarray:
        s = np.array(spots[:, ::-1] if self.swap else spots, dtype=float)
        if self.flip_rows:
            s[:, 0] = self.image.shape[0] - 1 - s[:, 0]
        if self.flip_columns:
            s[:, 1] = self.image.shape[1] - 1 - s[:, 1]
        return s


def slice_numbers(
    series: Series, number: int, mesh: TriangleMesh, mask: np.ndarray | None = None
) -> dict:
    """One structure on one slice: its contour against the image's edges and against the outline.

    ``mask``: the structure's pixels of the label map on this very slice, if there is one.
    """
    plane = series.plane(number)
    edge = rim(mesh, plane)
    out: dict = {
        "series": series.id, "slice": number, "contour_mm": round(len(edge.spots) * edge.each_mm, 1),
        "compared_with": "edges of the image within "
        f"{REACH_MM:g} mm" + ("" if mask is None else " and the outline of the label map"),
    }  # fmt: skip
    if len(edge.spots):
        image = plane.image
        found = edges_near(image, plane.pitch, edge, REACH_MM)
        out |= numbers(found, by_chance(image, plane.pitch, edge, REACH_MM))
    if mask is not None:
        held = filled(mesh, plane)
        both = 2 * (held & mask).sum()
        out["outline_overlap_pct"] = 100 * float(both / max(held.sum() + mask.sum(), 1))
        if len(edge.spots) and mask.any():
            d = np.abs(ndimage.map_coordinates(
                outline_distance(mask, plane.pitch), edge.spots.T, order=1, mode="nearest"
            ))  # fmt: skip
            out |= {"outline_mean_mm": float(d.mean()), "outline_p95_mm": float(np.percentile(d, 95))}
    return {k: round(v, 3) if isinstance(v, float) else v for k, v in out.items()}


def slice_look(
    series: Series,
    number: int,
    parts: Sequence[Part],
    *,
    scan: bool,
    masks: dict[str, np.ndarray] | None = None,
    side: int = SIDE,
    crop: tuple[slice, slice] | None = None,
) -> p.Picture:
    """The contours of the model on one original slice: now, before (blue) and the label map's."""
    s = _Slice(series.plane(number))
    lines = [(part, [s.turn(c) for c in contours(part.mesh, s.plane)]) for part in parts]
    earlier = [
        s.turn(c) for part in parts if part.before is not None for c in contours(part.before, s.plane)
    ]
    outlines = {k: s.array(m) for k, m in (masks or {}).items()}
    spots = [c for _, found in lines for c in found] + earlier
    spots += [np.argwhere(m).astype(float) for m in outlines.values() if m.any()]
    facts = {
        "series": series.id, "slice": number, "of": series.count, "direction": series.direction,
        "shown": [part.id for part, found in lines if found],
        "not_on_this_slice": [part.id for part, found in lines if not found],
        "scan_shown": scan,
    }  # fmt: skip
    if not spots:
        return p.Picture(np.zeros((64, 64, 3), np.uint8), facts, False)
    spots = np.concatenate(spots)
    box = crop or _box(spots, s.image.shape, s.pitch, p.MARGIN_MM * 0.6)
    near = _near(spots, s.image.shape, s.pitch, p.MARGIN_MM)
    if scan:
        base = p.only_near(p.grey(s.image, *p.window(s.image, near)), near)
    else:
        base = np.zeros((*s.image.shape, 3), np.uint8)
    longest = max((b.stop - b.start) * q for b, q in zip(box, s.pitch, strict=True))
    per_mm = min(side / longest, 12.0)
    canvas = p.Canvas.of(base, s.pitch, box, per_mm)
    width = 1.6 if side >= 500 else 1.1
    if not scan:
        for m in outlines.values():
            _pixel_outline(canvas, m, p.GREY)
    for c in earlier:
        canvas.line(c, p.BEFORE, width)
    for part, found in lines:
        for c in found:
            canvas.line(c, part.colour, width)
        if found and len(parts) > 1 and side >= 500:
            longest_line = max(found, key=len)
            p.write(canvas.rgb, part.id, tuple(canvas.spot(longest_line.mean(axis=0)).astype(int)),
                    part.colour, 13)  # fmt: skip
    p.write(canvas.rgb, f"{series.id} {number}/{series.count}", (4, 5), size=13)
    if side >= 500:
        p.mark_sides(canvas.rgb, s.sides)
        p.mark_scale(canvas.rgb, per_mm)
    return p.Picture(canvas.rgb, facts | {"sides": s.sides}, scan)


def _pixel_outline(canvas: p.Canvas, mask: np.ndarray, colour) -> None:
    """The steps of the pixels of a label map: what the contour is compared with."""
    m = np.pad(mask, 1)
    for axis in (0, 1):
        for r, c in np.argwhere(np.diff(m.astype(np.int8), axis=axis)):
            a = np.array([r, c], dtype=float) - 1
            a[axis] += 0.5
            b = a.copy()
            a[1 - axis] -= 0.5
            b[1 - axis] += 0.5
            canvas.line(np.stack([a, b]), colour, 1.0)


def montage(
    series: Series,
    slices: Sequence[int],
    parts: Sequence[Part],
    *,
    scan: bool,
    masks: dict[int, dict[str, np.ndarray]] | None = None,
    columns: int = 4,
    side: int = 300,
) -> p.Picture:
    """Several slices, all cut to the same box."""
    first = _Slice(series.plane(slices[0]))
    spots = np.concatenate([
        first.turn(first.plane.to_plane(m.points)[:, :2])
        for part in parts for m in (part.mesh, part.before) if m is not None
    ])  # fmt: skip
    box = _box(spots, first.image.shape, first.pitch, p.MARGIN_MM * 0.5)
    looks = [
        slice_look(series, n, parts, scan=scan, side=side, crop=box, masks=(masks or {}).get(n))
        for n in slices
    ]
    facts = {"series": series.id, "slices": list(slices), "scan_shown": scan,
             "direction": series.direction, "sides": first.sides}  # fmt: skip
    return p.Picture(p.beside([x.rgb for x in looks], columns), facts, scan)


def simulated_look(series: Series, number: int, parts: Sequence[Part], *, side: int = 560) -> p.Picture:
    """The original slice and the slice of the model alone, with the image's own middle grey values.

    The model has no texture: every part gets one grey value, the median of the image inside it.
    What can be compared is where the edges are, not what lies within them.
    """
    s = _Slice(series.plane(number))
    spots = [s.turn(c) for part in parts for c in contours(part.mesh, s.plane)]
    facts = {"series": series.id, "slice": number, "scan_shown": True, "sides": s.sides}
    if not spots:
        return p.Picture(np.zeros((64, 64, 3), np.uint8), facts, False)
    spots = np.concatenate(spots)
    near = _near(spots, s.image.shape, s.pitch, p.MARGIN_MM)
    low, high = p.window(s.image, near)
    held = {part.id: filled(part.mesh, s.plane) for part in parts}
    grey = [(part.mesh, float(np.median(s.plane.image[held[part.id]])))
            for part in parts if held[part.id].any()]  # fmt: skip
    inside = np.any(list(held.values()), axis=0)
    around = ndimage.binary_dilation(inside, iterations=4) & ~ndimage.binary_dilation(inside)
    base = float(np.median(s.plane.image[around])) if around.any() else low
    alone = s.array(simulated(grey, s.plane, base))
    box = _box(spots, s.image.shape, s.pitch, p.MARGIN_MM * 0.6)
    longest = max((b.stop - b.start) * q for b, q in zip(box, s.pitch, strict=True))
    out = []
    for image, name in ((s.image, "image"), (alone, "model")):
        canvas = p.Canvas.of(p.only_near(p.grey(image, low, high), near), s.pitch, box, side / longest)
        p.write(canvas.rgb, name, (4, 5), size=13)
        p.mark_sides(canvas.rgb, s.sides)
        out.append(canvas.rgb)
    p.mark_scale(out[0], side / longest)
    x, y = (np.asarray(v)[near] for v in (s.image, alone))
    facts["likeness"] = round(float(np.corrcoef(x, y)[0, 1]), 3) if y.std() > 0 else None
    return p.Picture(p.beside(out, 2), facts, True)


# -- the surface itself ------------------------------------------------------------------

#: Colours of the three classes of ``trasluz.modeler.classes``: seen, between, inferred.
CLASS_COLOURS = np.array([[232, 216, 186], [150, 178, 206], [226, 120, 60]], dtype=float)
SIDES = ("front", "back", "left_side", "right_side", "head", "foot")


def _view_of(meshes: Sequence[TriangleMesh], name: str, side: int) -> tuple[View, float]:
    points = np.concatenate([m.points for m in meshes])
    low, high = points.min(axis=0), points.max(axis=0)
    centre = (low + high) / 2
    if name in ("head", "foot"):
        # From the foot, as axial slices are read: the patient's right on the left of the picture.
        ray = np.array([0, 0, 1.0 if name == "foot" else -1.0])
        column = np.array([1.0 if name == "foot" else -1.0, 0, 0])
        row = np.array([0, 1.0, 0])
        size = np.array([high[1] - low[1], high[0] - low[0]]) + 12
    else:
        ray = column = row = None
        across = high[0] - low[0] if name in ("front", "back") else high[1] - low[1]
        size = np.array([high[2] - low[2], across]) + 12
    pixel = float(size.max()) / side
    if ray is None:
        view = standard_view(name, centre, tuple(size), pixel, parallel=True)
        if np.cross(view.per_column, view.per_row) @ (centre - view.source) < 0:
            # A surface is looked at from the outside, not as a radiograph is read: that would be
            # its mirror image.
            view = View(view.source, view.corner + (view.shape[1] - 1) * view.per_column,
                        -view.per_column, view.per_row, view.shape)  # fmt: skip
        return view, pixel
    shape = tuple(np.maximum(np.round(size / pixel), 1).astype(int))
    corner = centre + 200 * ray - pixel * ((shape[1] - 1) / 2 * column + (shape[0] - 1) / 2 * row)
    return View(centre - 1e7 * ray, corner, column * pixel, row * pixel, shape), pixel


def shaded(mesh: TriangleMesh, view: View, colours: np.ndarray) -> np.ndarray:
    """The mesh as a solid body, lit from beside the eye. ``colours``: one, or one per point."""
    which, share = nearest(mesh, view)
    hit = which >= 0
    out = np.full((*view.shape, 3), 24.0)
    if not hit.any():
        return out.astype(np.uint8)
    rays = view.rays()[hit]
    at = view.source + share[hit][:, None] * rays
    corner = mesh.triangles[which[hit]]
    a, b, c = (mesh.points[corner[:, n]] for n in range(3))
    normal = np.cross(b - a, c - a)
    size = np.maximum(np.einsum("ij,ij->i", normal, normal), 1e-18)
    w1 = np.einsum("ij,ij->i", np.cross(at - a, c - a), normal) / size
    w2 = np.einsum("ij,ij->i", np.cross(b - a, at - a), normal) / size
    weights = np.clip(np.column_stack([1 - w1 - w2, w1, w2]), 0, 1)
    smooth = np.einsum("nc,ncx->nx", weights, mesh.point_normals()[corner])
    smooth /= np.maximum(np.linalg.norm(smooth, axis=1, keepdims=True), 1e-9)
    eye = -rays / np.linalg.norm(rays, axis=1, keepdims=True)
    column, row = (v / np.linalg.norm(v) for v in (view.per_column, view.per_row))
    lamp = eye - 0.5 * column - 0.6 * row
    lamp /= np.linalg.norm(lamp, axis=1, keepdims=True)
    light = 0.22 + 0.68 * np.clip(np.einsum("ij,ij->i", smooth, lamp), 0, 1)
    light += 0.12 * np.clip(np.einsum("ij,ij->i", smooth, eye), 0, 1)
    if colours.ndim == 1:
        base = np.tile(colours.astype(float), (len(at), 1))
    else:
        base = colours[corner[np.arange(len(at)), weights.argmax(axis=1)]]
    out[hit] = np.clip(base * light[:, None], 0, 255)
    return out.astype(np.uint8)


def together(a: TriangleMesh, b: TriangleMesh | None) -> TriangleMesh:
    """Two surfaces in one mesh, the first one's points first."""
    if b is None:
        return a
    return TriangleMesh(
        np.concatenate([a.points, b.points]),
        np.concatenate([a.triangles, b.triangles + len(a.points)]),
    )


def surface_look(
    now: TriangleMesh,
    side: str,
    *,
    before: TriangleMesh | None = None,
    classes: np.ndarray | None = None,
    colour: tuple[int, int, int] = (222, 206, 178),
    size: int = 600,
    beside: TriangleMesh | None = None,
) -> p.Picture:
    """The model from one side; with ``before``, the earlier surface on the left at the same scale.

    ``classes``: per point 0, 1 or 2, drawn in ``CLASS_COLOURS`` instead of the structure's colour.
    ``beside``: for a separate part, the structure it belongs to. It has the structure's colour and
    the part another.
    """
    if side not in SIDES:
        raise ValueError(f"side is one of {', '.join(SIDES)}")
    if beside is not None:
        part = np.tile(p.FRESH, (len(now.points), 1)) if classes is None else CLASS_COLOURS[classes]
        paint = np.concatenate([part, np.tile(colour, (len(beside.points), 1))]).astype(float)
        now = together(now, beside)
        view, pixel = _view_of([now], side, size)
        rgb = shaded(now, view, paint)
        p.mark_sides(rgb, view.sides())
        p.mark_scale(rgb, 1 / pixel)
        return p.Picture(rgb, {"seen_from": side, "sides": view.sides(),
                               "drawn_with_its_structure": True}, False)  # fmt: skip
    view, pixel = _view_of([now] if before is None else [now, before], side, size)
    paint = np.array(colour) if classes is None else CLASS_COLOURS[classes]
    pictures = [shaded(now, view, paint)]
    if before is not None:
        pictures.insert(0, shaded(before, view, np.array(colour)))
        p.write(pictures[0], "before", (4, 5), size=13)
        p.write(pictures[1], "now", (4, 5), size=13)
    p.mark_sides(pictures[0], view.sides())
    p.mark_scale(pictures[0], 1 / pixel)
    facts = {"seen_from": side, "sides": view.sides(), "before_and_now": before is not None,
             "coloured_by": "colour" if classes is None else "class"}  # fmt: skip
    return p.Picture(p.beside(pictures, 2), facts, False)


# -- shadows -----------------------------------------------------------------------------


def shadow_rim(mesh: TriangleMesh, view: View, least_mm: float = 0.5):
    """The outline of a mesh's shadow, as points with normals out of it."""
    depth = thickness(mesh, view)
    lines = level_lines(depth - least_mm)
    spots, ways = [], []
    pitch = np.array([view.pixel_mm] * 2)
    for line in lines:
        s, n = resampled(line, pitch, view.pixel_mm)
        spots.append(s)
        ways.append(n)
    if not spots:
        return Rim(np.zeros((0, 2)), np.zeros((0, 2)), view.pixel_mm), lines
    s, n = np.concatenate(spots), np.concatenate(ways)
    ahead = ndimage.map_coordinates(depth, (s + 1.5 * n).T, order=1, mode="nearest")
    behind = ndimage.map_coordinates(depth, (s - 1.5 * n).T, order=1, mode="nearest")
    return Rim(s, np.where((ahead > behind)[:, None], -n, n), view.pixel_mm), lines


def level_lines(field: np.ndarray) -> list[np.ndarray]:
    """The zero lines of a picture as closed (row, column) lines."""
    f = np.pad(field, 1, constant_values=min(float(field.min()), -1.0))
    image = vtkImageData()
    image.SetDimensions(f.shape[1], f.shape[0], 1)
    image.GetPointData().SetScalars(numpy_to_vtk(f.astype(np.float32).ravel(), deep=True))
    cut = vtkFlyingEdges2D()
    cut.SetInputData(image)
    cut.SetValue(0, 0.0)
    strip = vtkStripper()
    strip.SetInputConnection(cut.GetOutputPort())
    strip.SetMaximumLength(1_000_000)
    strip.Update()
    made = strip.GetOutput()
    if not made.GetNumberOfPoints():
        return []
    points = vtk_to_numpy(made.GetPoints().GetData())[:, [1, 0]].astype(float) - 1
    start = vtk_to_numpy(made.GetLines().GetOffsetsArray())
    join = vtk_to_numpy(made.GetLines().GetConnectivityArray())
    return [points[join[a:b]] for a, b in pairwise(start) if b - a > 3]


def shadow_look(
    image: np.ndarray | None,
    view: View,
    parts: Sequence[Part],
    *,
    side: int = SIDE,
) -> p.Picture:
    """The outlines of the parts' shadows on a radiograph, or on a projection of the scan.

    ``image`` None: on the model's own thickness instead, so that no pixel of the study is shown.
    """
    pitch = np.array([view.pixel_mm] * 2)
    lines = [(part, shadow_rim(part.mesh, view)[1]) for part in parts]
    spots = np.concatenate([c for _, found in lines for c in found])
    near = _near(spots, view.shape, pitch, p.MARGIN_MM)
    whole = thickness(joined(*(part.mesh for part in parts)), view)
    near |= whole > 0
    if image is None:
        base = p.grey(np.sqrt(whole), 0, float(np.sqrt(whole.max())) * 1.1)
    else:
        base = p.only_near(p.grey(image, *p.window(image, near)), near)
    box = _box(spots, view.shape, pitch, p.MARGIN_MM * 0.6)
    longest = max((b.stop - b.start) * view.pixel_mm for b in box)
    canvas = p.Canvas.of(base, pitch, box, side / longest)
    for part, found in lines:
        for c in found:
            canvas.line(c, part.colour, 1.4)
        if found and len(parts) <= 14:
            p.write(canvas.rgb, part.id, tuple(canvas.spot(max(found, key=len).mean(axis=0)).astype(int)),
                    part.colour, 12)  # fmt: skip
    p.mark_sides(canvas.rgb, view.sides())
    p.mark_scale(canvas.rgb, side / longest)
    return p.Picture(canvas.rgb, {"sides": view.sides(), "scan_shown": image is not None,
                                  "shown": [part.id for part in parts]}, image is not None)  # fmt: skip


def shadow_numbers(image: np.ndarray, view: View, mesh: TriangleMesh, reach_mm: float = 4.0) -> dict:
    """The outline of one part's shadow against the edges of a radiograph.

    Lengths are measured at the body, not at the detector, where everything looks larger.
    """
    share = float(np.median(view.project(mesh.points)[1]))
    pitch = np.array([view.pixel_mm * share] * 2)
    edge, _ = shadow_rim(mesh, view)
    if not len(edge.spots):
        return {"places": 0}
    # Bone is denser than what lies beside it, so the picture gets darker outwards.
    how = {"rises": -1, "blur_px": max(0.5 / pitch[0], 0.7)}
    found = edges_near(image, pitch, edge, reach_mm, **how)
    out = numbers(found, by_chance(image, pitch, edge, reach_mm, **how))
    return {k: round(v, 3) if isinstance(v, float) else v for k, v in out.items()} | {
        "compared_with": f"edges of the radiograph within {reach_mm:g} mm, measured at the body"
    }
