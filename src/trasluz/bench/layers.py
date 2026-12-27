"""Contours as vectors: one layer per source, on every slice of every series, and all of them in 3D.

A *line* is a closed polygon of (row, column) positions on one slice, with fractions of a pixel.
``slice_svg`` stacks the layers of one slice over its image, in millimetres, with the matrix that
places the sheet in the body. Outlines are written as cubic curves that stay within a quarter of a
pixel of the points they were found at (``curve``). ``cage`` gives the outlines of every series in the millimetres of
the home series: the wire frame a modeller works to, readable by Blender as an OBJ file.

An SVG with ``scan=True`` holds pixels of the study. It is a study image and is kept like one.
"""

from __future__ import annotations

import base64
from collections.abc import Mapping

import numpy as np
from scipy import interpolate
from scipy.spatial import cKDTree

from trasluz.mesh import TriangleMesh
from trasluz.prepare.refine import can_refine, refine_labels
from trasluz.simulate.looks import level_lines
from trasluz.simulate.picture import draw_line, grey, png, window
from trasluz.simulate.section import Plane, contours, plane_of

from .build import _weights
from .case import Case, View
from .recipe import Recipe

Lines = dict[int, list[np.ndarray]]
"""By slice number, from 1."""

#: A drawn curve stays within this of every point of the outline it stands for, in pixels; and one
#: piece of it is about this long, in pixels.
CURVE_TOLERANCE, CURVE_PIECE = 0.25, 4.0
COLOURS = {"model": "#4aa3ff", "traced": "#ffb000", "variant": "#ff4fd8"}


def _plane(view: View, number: int) -> Plane:
    return plane_of(view.image, view.axis, number - 1)


def _slices(view: View, field: np.ndarray) -> Lines:
    out = {}
    for n in range(field.shape[view.axis]):
        part = np.take(field, n, axis=view.axis)
        if (part > 0).any():
            lines = level_lines(part)
            if lines:
                out[n + 1] = lines
    return out


def model_lines(view: View, label: int) -> Lines:
    """The outline as the segmentation model gave it: along the borders of its pixels."""
    return _slices(view, (view.labels.data == label).astype(np.float32) - 0.5)


def traced_lines(case: Case, view: View, label: int, recipe: Recipe) -> Lines:
    """The outline after the recipe moved it to the image's edge. Where the series is no finer
    than the model there is nothing to trace, and the model's outline comes back."""
    if recipe.outline != "image" or not can_refine(view.image, case.model_mm):
        return model_lines(view, label)
    done = refine_labels(view.image, view.only([label]), case.model_mm, _weights(case, recipe))
    near = np.maximum(done.outline.data.astype(np.float32), 1e-3)
    return _slices(view, np.where(done.labels.data == label, near, -near))


def section_lines(case: Case, view: View, mesh: TriangleMesh) -> Lines:
    """A surface (in home millimetres) cut at every slice of a series."""
    m = case.moved(view.id).matrix
    there = TriangleMesh(mesh.points @ m[:3, :3].T + m[:3, 3], mesh.triangles)
    height = view.image.patient_to_index(there.points)[:, view.axis]
    out = {}
    for n in range(max(int(np.ceil(height.min())), 0), min(int(np.floor(height.max())), view.image.shape[view.axis] - 1) + 1):
        lines = [c[:-1] for c in contours(there, _plane(view, n + 1)) if len(c) > 3]
        if lines:
            out[n + 1] = lines
    return out


def to_home(case: Case, view: View, number: int, line: np.ndarray) -> np.ndarray:
    """A line of a slice as points in the millimetres of the home series."""
    back = np.linalg.inv(case.moved(view.id).matrix)
    return _plane(view, number).place(line) @ back[:3, :3].T + back[:3, 3]


def cage(case: Case, label: int, recipe: Recipe) -> dict[str, list[np.ndarray]]:
    """Every outline of a structure, of every series that could be registered, in home millimetres."""
    out = {}
    for view in case.views:
        if not case.moved(view.id).accepted:
            continue
        lines = traced_lines(case, view, label, recipe)
        out[view.id] = [to_home(case, view, n, line) for n, some in lines.items() for line in some]
    return out


def cage_obj(lines: Mapping[str, list[np.ndarray]]) -> str:
    """Wavefront OBJ, one object per series, each outline a closed polyline. Millimetres, LPS."""
    text, first = ["# outlines of one structure; millimetres, patient LPS"], 1
    for view_id, some in lines.items():
        text.append(f"o {view_id}")
        for line in some:
            text += [f"v {x:.3f} {y:.3f} {z:.3f}" for x, y, z in line]
            ring = [*range(first, first + len(line)), first]
            text.append("l " + " ".join(map(str, ring)))
            first += len(line)
    return "\n".join(text) + "\n"


def slice_png(
    view: View, number: int, layers: Mapping[str, list[np.ndarray]], *, margin_mm: float = 12.0, zoom: int = 5
) -> bytes:
    """The same sheet as a picture, for a reader that cannot open an SVG. Holds pixels of the study."""
    plane = _plane(view, number)
    spots = np.concatenate([line for some in layers.values() for line in some] or [np.zeros((1, 2))])
    lo = np.maximum(np.floor(spots.min(0) - margin_mm / plane.pitch), 0).astype(int)
    hi = np.minimum(np.ceil(spots.max(0) + margin_mm / plane.pitch) + 1, plane.image.shape).astype(int)
    part = plane.image[lo[0] : hi[0], lo[1] : hi[1]]
    rgb = np.kron(grey(part, *window(part)), np.ones((zoom, zoom, 1), np.uint8))
    for name, some in layers.items():
        colour = tuple(int(COLOURS.get(name.split(":")[0], "#ffffff")[i : i + 2], 16) for i in (1, 3, 5))
        for line in some:
            draw_line(rgb, (np.vstack([line, line[:1]]) - lo + 0.5) * zoom - 0.5, colour, 1.6)
    return png(rgb)


def inside(points: np.ndarray, lines: list[np.ndarray]) -> np.ndarray:
    """Which (row, column) points lie inside the closed lines, a hole inside a line being outside."""
    hit = np.zeros(len(points), bool)
    y, x = points[:, 0][:, None], points[:, 1][:, None]
    for line in lines:
        y0, x0 = line[:, 0][None], line[:, 1][None]
        y1, x1 = np.roll(line[:, 0], -1)[None], np.roll(line[:, 1], -1)[None]
        crosses = ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / np.where(y1 == y0, 1e-12, y1 - y0) + x0)
        hit ^= (crosses.sum(1) % 2).astype(bool)
    return hit


def curve(line: np.ndarray, tolerance: float = CURVE_TOLERANCE) -> tuple[np.ndarray, float] | None:
    """A closed line as cubic Bézier pieces, (n, 4, 2) in the line's own units, and how far the
    curve and the line are apart at most.

    A periodic cubic spline is fitted as loosely as it can be while the two stay within
    ``tolerance`` (in pixels) of each other: every point of the line from the curve, and every
    part of the curve from the line. So the curve takes away the wiggle of single pixels and
    nothing larger, and it cannot swing out between two points. None: no such curve was found,
    and the line itself should be drawn.
    """
    line = np.asarray(line, float)
    line = line[np.linalg.norm(line - np.roll(line, 1, axis=0), axis=1) > 1e-6]
    m = len(line)
    if m < 8:
        return None
    closed = np.vstack([line, line[:1]])
    length = np.linalg.norm(np.diff(closed, axis=0), axis=1).sum()
    pieces = max(8, int(np.ceil(length / CURVE_PIECE)))
    for loose in (1.0, 0.5, 0.25, 0.1, 0.03, 0.0):
        try:
            knots, _ = interpolate.splprep(closed.T, per=True, s=loose * m * tolerance**2, k=3)
        except (ValueError, TypeError):
            continue
        u = np.linspace(0, 1, pieces + 1)
        at = np.array(interpolate.splev(u, knots)).T
        slope = np.array(interpolate.splev(u, knots, der=1)).T / pieces
        fine = np.array(interpolate.splev(np.linspace(0, 1, 8 * m, endpoint=False), knots)).T
        off = max(float(cKDTree(fine).query(line)[0].max()), _from_line(fine, closed))
        if off <= tolerance:
            return np.stack([at[:-1], at[:-1] + slope[:-1] / 3, at[1:] - slope[1:] / 3, at[1:]], 1), off
    return None


def _from_line(points: np.ndarray, closed: np.ndarray) -> float:
    """The largest distance from one of the points to the closed line of straight pieces."""
    start, along = closed[:-1], np.diff(closed, axis=0)
    worst = 0.0
    for some in np.array_split(points, max(1, len(points) * len(start) // 2_000_000 + 1)):
        rel = some[:, None, :] - start[None]
        t = np.clip((rel * along).sum(-1) / (along * along).sum(-1), 0, 1)
        gap = np.linalg.norm(rel - t[..., None] * along, axis=-1).min(axis=1)
        worst = max(worst, float(gap.max()))
    return worst


def _path(line: np.ndarray, lo: np.ndarray, pitch: np.ndarray, curved: bool) -> str:
    def spot(p: np.ndarray) -> str:
        y, x = (p - lo + 0.5) * pitch
        return f"{x:.2f} {y:.2f}"

    fitted = curve(line) if curved else None
    if fitted is None:
        return "M" + " L".join(spot(p) for p in line) + " Z"
    return f"M{spot(fitted[0][0, 0])} " + " ".join(f"C{spot(b[1])} {spot(b[2])} {spot(b[3])}" for b in fitted[0]) + " Z"


def slice_svg(
    view: View,
    number: int,
    layers: Mapping[str, list[np.ndarray]],
    *,
    scan: bool = True,
    margin_mm: float = 12.0,
    curved: bool = True,
) -> str:
    """One slice as a sheet in millimetres: the image below (if ``scan``), one group per layer.

    The name of a layer up to the first ':' chooses its colour. ``data-to-lps`` on the root takes
    (x, y) of the sheet to patient LPS millimetres of that series: x y 1 times the 3 x 3 rows.
    """
    plane = _plane(view, number)
    pitch = plane.pitch
    spots = np.concatenate([line for some in layers.values() for line in some] or [np.zeros((1, 2))])
    lo = np.maximum(np.floor(spots.min(0) - margin_mm / pitch), 0).astype(int)
    hi = np.minimum(np.ceil(spots.max(0) + margin_mm / pitch) + 1, plane.image.shape).astype(int)
    size = (hi - lo) * pitch
    corner = plane.place(np.array([lo - 0.5]))[0]
    to_lps = np.column_stack([plane.to_mm[:3, 1] / pitch[1], plane.to_mm[:3, 0] / pitch[0], corner])
    place = " ".join(f"{x:.5f}" for x in to_lps.ravel())
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size[1]:.2f} {size[0]:.2f}" '
        f'width="{size[1]:.2f}mm" height="{size[0]:.2f}mm" data-series="{view.id}" data-slice="{number}" '
        f'data-to-lps="{place}">'
    )
    text = [head, "<desc>Rows and columns of the series' own slice, not turned upright. Units are millimetres.</desc>"]
    if scan:
        part = plane.image[lo[0] : hi[0], lo[1] : hi[1]]
        data = base64.b64encode(png(grey(part, *window(part)))).decode()
        text.append(
            f'<image id="scan" width="{size[1]:.2f}" height="{size[0]:.2f}" preserveAspectRatio="none" '
            f'style="image-rendering:pixelated" href="data:image/png;base64,{data}"/>'
        )
    for name, some in layers.items():
        colour = COLOURS.get(name.split(":")[0], "#ffffff")
        # The model's outline is drawn as it is, steps and all: it is what the model gave.
        smooth = curved and name.split(":")[0] != "model"
        text.append(
            f'<g id="{name}" fill="none" stroke="{colour}" stroke-width="1.5" stroke-linejoin="round" '
            'vector-effect="non-scaling-stroke">'
        )
        text += [f'<path vector-effect="non-scaling-stroke" d="{_path(line, lo, pitch, smooth)}"/>' for line in some]
        text.append("</g>")
    return "\n".join(text) + "\n</svg>\n"
