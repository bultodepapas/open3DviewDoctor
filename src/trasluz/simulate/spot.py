"""One spot of a model, large: the contours on the slice through it, and the surface around it.

A reviewed template like those of ``looks.py``: it takes a point that a script found and draws
no more than contours, the pixels' outline of the label map and the rendered surface. Pixels of the image
come in only with ``scan``, and only where the spot lies on a slice: between two slices there are none.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import numpy as np

from trasluz.mesh import TriangleMesh

from . import picture as p
from .looks import SIDES, _near, _pixel_outline, _Slice, _view_of, shaded, together
from .project import View, nearest
from .section import Plane, contours
from .study import Series

#: Half the height of what is shown around the spot, in mm: on the slice, and of the surface.
ON_SLICE_MM, IN_3D_MM = 14.0, 26.0
#: Side of one panel, in pixels. Three stand side by side.
SIDE = 520
#: A spot closer to a slice than this share of the interval lies on it.
ON_IT = 0.25
RING, OUTSIDE, INSIDE = (255, 90, 200), (226, 120, 60), (70, 130, 220)
NEXT = (105, 105, 105)
_PIXELS = 16


def spot_look(
    series: Series,
    place: np.ndarray,
    now: TriangleMesh,
    *,
    scan: bool,
    masks: dict[int, np.ndarray],
    before: TriangleMesh | None = None,
    beside: TriangleMesh | None = None,
    off: np.ndarray | None = None,
    colour: tuple[int, int, int] = (222, 206, 178),
    refused: bool = False,
) -> p.Picture:
    """``before``: the measured surface, blue on the slice and a panel of its own. ``beside``: the
    structure that a separate part belongs to, drawn with it. ``masks``: the structure's pixels, by
    number of the slice. ``off``: per point of ``now``, 1 where it lies outside what the slices
    show, -1 where it lies inside, 0 otherwise."""
    height = float(series.heights(place[None])[0])
    number = int(np.clip(np.rint(height), 1, series.count))
    rest = height - number
    on_it = abs(rest) <= ON_IT
    beyond = not 0.5 <= height <= series.count + 0.5
    slices = [number]
    if not on_it and not beyond and 1 <= number + int(np.sign(rest)) <= series.count:
        slices.append(number + int(np.sign(rest)))
    panels = [_on_slice(series, number, 0.0 if on_it else rest, place, now, before or beside,
                        [masks.get(n) for n in slices], scan and on_it,
                        "-".join(str(n) for n in sorted(slices)))]  # fmt: skip
    side, opened = _side(place, together(now, beside))
    view = _close(_view_of([now], side, SIDE)[0], place)
    panels.append(_surface(now, beside, view, place, off, colour, opened))
    if before is not None:
        panels.append(_surface(before, None, view, place, None, colour, opened))
    names = ["now, not accepted" if refused else "now", "measured"]
    for panel, name in zip(panels[1:], names, strict=False):
        p.write(panel, name, (4, 5), size=13)
    facts = {
        "series": series.id, "slice": number, "of": series.count, "direction": series.direction,
        "place_lies": "on_this_slice" if on_it else "beyond_the_scan" if beyond else "between_slices",
        "between": sorted(slices) if len(slices) > 1 else None,
        "ring": "the place, in every panel",
        "contours": "coloured: this shape; blue: "
        + ("the measured surface" if beside is None else "its structure")
        + "; grey: the outline that was found" + (", darker on the further slice" if len(slices) > 1 else ""),
        "in_3d_seen_from": side, "in_3d_cut_open": opened,
        "in_3d_colours": None if off is None else "orange: outside what the slices show, blue: inside it, "
        "each by more than a pixel",
        "scan_shown": bool(scan and on_it),
    }  # fmt: skip
    return p.Picture(p.beside(panels, len(panels)), facts, bool(scan and on_it))


def _on_slice(
    series: Series, number: int, rest: float, place: np.ndarray, now: TriangleMesh,
    other: TriangleMesh | None, masks: Sequence[np.ndarray | None], scan: bool,
    name: str,
) -> np.ndarray:  # fmt: skip
    s = _Slice(series.plane(number))
    # The plane's own third axis may run against the numbers of the slices.
    up = s.plane.to_plane(place[None])[0]
    spot = s.turn(up[None, :2])[0]
    lift = _where_it_is(now, s.plane, float(up[2])) if rest else 0.0
    half = ON_SLICE_MM / s.pitch
    low = np.maximum(np.floor(spot - half), 0).astype(int)
    high = np.minimum(np.ceil(spot + half) + 1, s.image.shape).astype(int)
    if (high - low < 2).any():  # past the edge of the images
        low, high = np.clip(low, 0, np.array(s.image.shape) - 2), np.maximum(high, low + 2)
    box = (slice(int(low[0]), int(high[0])), slice(int(low[1]), int(high[1])))
    if scan:
        near = _near(spot[None], s.image.shape, s.pitch, p.MARGIN_MM)
        base = p.only_near(p.grey(s.image, *p.window(s.image, near)), near)
    else:
        base = np.zeros((*s.image.shape, 3), np.uint8)
    longest = max((b.stop - b.start) * q for b, q in zip(box, s.pitch, strict=True))
    per_mm = SIDE / longest
    canvas = p.Canvas.of(base, s.pitch, box, per_mm)
    for mask, shade in reversed(list(zip(masks, (p.GREY, NEXT), strict=False))):
        if mask is not None:
            inside = np.zeros(s.image.shape, bool)  # a little more, so that the crop has no edge
            inside[max(low[0] - 2, 0) : high[0] + 2, max(low[1] - 2, 0) : high[1] + 2] = True
            _pixel_outline(canvas, s.array(mask) & inside, shade)
    for mesh, shade in ((other, p.BEFORE), (now, p.FRESH)):
        for line in contours(mesh, s.plane, lift) if mesh is not None else ():
            canvas.line(s.turn(line), shade, 1.8)
    _ring(canvas.rgb, canvas.spot(spot[None])[0])
    p.write(canvas.rgb, f"{series.id} {name}/{series.count}", (4, 5), size=13)
    p.mark_sides(canvas.rgb, s.sides)
    p.mark_scale(canvas.rgb, per_mm)
    return canvas.rgb


def _where_it_is(mesh: TriangleMesh, plane: Plane, height: float) -> float:
    """The height of the cut. At the very end of a shape a plane only touches it, so there it is cut
    a little further in."""
    heights = plane.to_plane(mesh.points)[:, 2]
    low, high = float(heights.min()), float(heights.max())
    inward = min(0.1, (high - low) / 4)
    return float(np.clip(height, low + inward, high - inward))


def _ring(rgb: np.ndarray, at: np.ndarray) -> None:
    turn = np.linspace(0, 2 * np.pi, 60)
    p.draw_line(rgb, at + _PIXELS * np.column_stack([np.cos(turn), np.sin(turn)]), RING, 2.2)


# -- the surface around it ----------------------------------------------------------------


def _close(view: View, place: np.ndarray, half_mm: float = IN_3D_MM, side: int = SIDE) -> View:
    """The same direction, with the place in the middle."""
    column, row = (v / np.linalg.norm(v) for v in (view.per_column, view.per_row))
    ray = np.cross(column, row)  # into the picture: ``_view_of`` gives no mirror images
    pixel = 2 * half_mm / side
    corner = place + 400 * ray - pixel * (side - 1) / 2 * (column + row)
    return replace(view, source=place - 1e7 * ray, corner=corner, per_column=column * pixel,
                   per_row=row * pixel, shape=(side, side))  # fmt: skip


def _side(place: np.ndarray, mesh: TriangleMesh) -> tuple[str, bool]:
    """The standard side that the place faces most among those that see it. If something stands
    before it on every side: the one it faces, cut open."""
    near = int(np.linalg.norm(mesh.points - place, axis=1).argmin())
    normal, best = mesh.point_normals()[near], []
    for name in SIDES:
        view = _close(_view_of([mesh], name, 8)[0], place, 0.6, 5)
        ray = (place - view.source) / np.linalg.norm(place - view.source)
        which, share = nearest(mesh, view)
        hit = which >= 0
        at = view.source + share[hit][:, None] * view.rays()[hit]
        seen = bool(len(at)) and float(np.abs((at - place) @ ray).min()) < 1.5
        best.append((seen, float(-ray @ normal), name))
    seen, _, name = max(best)
    return name, not seen


def _surface(
    mesh: TriangleMesh, beside: TriangleMesh | None, view: View, place: np.ndarray,
    off: np.ndarray | None, colour, opened: bool,
) -> np.ndarray:  # fmt: skip
    paint = np.tile(np.array(colour, dtype=float), (len(mesh.points), 1))
    if beside is not None:
        paint[:] = p.FRESH
        paint = np.concatenate([paint, np.tile(np.array(colour, float), (len(beside.points), 1))])
    elif off is not None:
        paint[off > 0], paint[off < 0] = OUTSIDE, INSIDE
    whole = together(mesh, beside)
    if opened:
        ray = (place - view.source) / np.linalg.norm(place - view.source)
        before = (whole.points[whole.triangles] - place) @ ray < -1.0
        whole = TriangleMesh(whole.points, whole.triangles[~before.any(axis=1)])
    out = shaded(whole, view, paint)
    _ring(out, (np.array(view.shape) - 1) / 2)
    p.mark_sides(out, view.sides())
    p.mark_scale(out, 1 / view.pixel_mm)
    return out


__all__ = ["spot_look"]
