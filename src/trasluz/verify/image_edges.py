"""Does a surface lie where the image has its edge? A number that needs no truth.

The measure
-----------
Points are spread evenly over a surface, on the measured slices only. At each the image is read
along the normal, 2.5 mm either way. The edge is the steepest place there, in the direction
(brighter or darker outside) that the surface around the point says; it must be at least half as
steep as is usual for that neighbourhood. ``on_edge`` is the share of points whose edge lies within
the tolerance: half a millimetre, or one pixel where pixels are larger.

What it is worth
----------------
A share by itself says little: in a busy image there is always some edge nearby. So the same share
is measured for the surface pushed 1.5 mm in and out (``displaced``).

An outline that was drawn with an image scores well on that image even if it follows noise. On the
image it was drawn with, the number is therefore only a description. Evidence comes from an image
that had no part in it: another series of the same study (``judge``), whose noise is its own.
``confirmed`` compares the outline with the model's own outline on that image and on no other.

The measure says that a surface follows an edge of the image. It does not say the edge is the
right one.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from trasluz.core.gates import GateResult, Outcome
from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh
from trasluz.mesh.threads import in_threads

TOLERANCE_MM = 0.5
DISPLACED_MM = 1.5
WINDOW_MM = 2.5
AROUND_MM = 8.0
#: Against the usual steepness around a point.
MIN_STRENGTH = 0.5
#: From the middle of a thick slice, in slice intervals; and the normal against the slice (sine).
NEAR_SLICE, MAX_TILT = 0.2, 0.35
#: Differences between two shares below this are not told apart.
MARGIN = 0.02
#: Fewer points than this say nothing about a structure.
MIN_POINTS = 200


@dataclass(frozen=True)
class EdgeAgreement:
    points: int
    on_edge: float
    """Share of the surface on an edge of the image, 0 to 1."""
    displaced: float
    """The same for the surface pushed in and out: what is met by chance."""
    offset_mm: float
    """Median distance from the surface to the edge, where there is one."""


def outline_points(
    labels: Volume, label: int, outline: Volume | None = None, step_mm: float = 0.0
) -> tuple[np.ndarray, np.ndarray]:
    """Places where the outline of a label crosses between two pixels of a slice, and the normals
    there. Both in LPS mm.

    ``outline``: distance of each voxel centre to the outline, where known. ``step_mm``: the
    steps of a coarser grid, which a blur of 0.4 of them removes; for a label map as a model gave it.
    """
    spacing = np.array(labels.spacing)
    axis = int(spacing.argmax()) if spacing.max() > 1.5 * np.median(spacing) else None
    flat = [a for a in range(3) if a != axis]
    where = np.argwhere(labels.data == label)
    if not len(where):
        return np.zeros((0, 3)), np.zeros((0, 3))
    room = np.array([1 if a == axis else int(np.ceil(4 / spacing[a])) for a in range(3)])
    lo, hi = np.maximum(where.min(0) - room, 0), np.minimum(where.max(0) + room + 1, labels.shape)
    box = tuple(slice(a, b) for a, b in zip(lo, hi, strict=True))
    mask = labels.data[box] == label
    soft = np.array([0.0 if a == axis else 1 / spacing[a] for a in range(3)])
    if outline is not None:
        near = np.maximum(outline.data[box].astype(np.float32), 1e-3)
        value = np.where(mask, near, -near)
    elif step_mm:
        share = ndimage.gaussian_filter(mask.astype(np.float32), 0.4 * step_mm * soft)
        count = int(mask.sum())
        level = -np.partition(-share.ravel(), count - 1)[count - 1]
        value = share - np.clip(level, 0.3, 0.7)
        mask = value > 0
    else:
        value = np.where(mask, 0.5, -0.5)
    bowl = ndimage.gaussian_filter((labels.data[box] == label).astype(np.float32), 0.8 * soft)
    slope = [
        -np.gradient(bowl, spacing[a], axis=a) if a in flat else np.zeros_like(bowl)
        for a in range(3)
    ]
    places, normals = [], []
    for a in flat:
        first = [slice(None)] * 3
        second = [slice(None)] * 3
        first[a], second[a] = slice(None, -1), slice(1, None)
        at = np.argwhere(mask[tuple(first)] != mask[tuple(second)])
        u, v = at, at + np.eye(3, dtype=int)[a]
        p, q = np.abs(value[tuple(u.T)]), np.abs(value[tuple(v.T)])
        along = (p / np.maximum(p + q, 1e-9))[:, None]
        n = np.stack([(s[tuple(u.T)] + s[tuple(v.T)]) / 2 for s in slope], 1)
        size = np.linalg.norm(n, axis=1)
        # A slanted outline crosses the lines of a grid more often than its length says.
        n /= np.maximum(size, 1e-9)[:, None]
        keep = (size > 1e-6) & (np.abs(n[:, a]) >= max(np.sqrt(1 / len(flat)) - 1e-6, 0))
        places.append((u + along * np.eye(3)[a] + lo)[keep])
        normals.append(n[keep])
    points, away = np.concatenate(places), np.concatenate(normals)
    return labels.index_to_patient(points), away @ labels.direction.T


def surface_points(mesh: TriangleMesh) -> tuple[np.ndarray, np.ndarray]:
    """The corners of a surface and the outward normals there, in LPS mm, for ``edge_agreement``."""
    normals = np.zeros_like(mesh.points, dtype=np.float64)
    area = mesh.area_vectors()
    for corner in range(3):
        np.add.at(normals, mesh.triangles[:, corner], area)
    size = np.linalg.norm(normals, axis=1)
    return mesh.points[size > 0], normals[size > 0] / size[size > 0][:, None]


def _profiles(image: Volume, points: np.ndarray, normals: np.ndarray, t: np.ndarray) -> np.ndarray:
    """The slope of the image going outwards, at distances ``t`` from each point."""
    step = t[1] - t[0]
    turn = np.linalg.inv(image.affine)
    foot, along = image.patient_to_index(points), normals @ turn[:3, :3].T
    at = np.append(t - step / 2, t[-1] + step / 2)
    values = np.stack(
        [
            ndimage.map_coordinates(
                image.data, (foot + along * x).T, order=1, mode="nearest", output=np.float32
            )
            for x in at
        ],
        1,
    )
    return np.diff(values, axis=1) / step


def edge_agreement(
    image: Volume, points: np.ndarray, normals: np.ndarray, *, blurred: bool = False
) -> EdgeAgreement | None:
    """``points`` and ``normals`` in LPS mm. ``image`` is blurred by a pixel unless it already is.

    None when too few points lie in the image to say anything.
    """
    spacing = np.array(image.spacing)
    pixel = float(np.sort(spacing)[1])
    if not blurred:
        image = blur(image)
    q = image.patient_to_index(points)
    inside = np.all((q >= 0) & (q <= np.array(image.shape) - 1), axis=1)
    if spacing.max() > 1.5 * pixel:
        # Thick slices are sharp only within themselves: near a slice, looking along it.
        axis = int(spacing.argmax())
        inside &= np.abs(q[:, axis] - np.rint(q[:, axis])) <= NEAR_SLICE
        inside &= np.abs(normals @ image.direction[:, axis]) <= MAX_TILT
    points, normals = points[inside], normals[inside]
    if len(points) < MIN_POINTS:
        return None
    step = min(pixel / 2, 0.25)
    room = WINDOW_MM + DISPLACED_MM
    half = int(np.ceil(room / step))
    t = np.arange(-half, half + 1) * step
    slope = _profiles(image, points, normals, t)

    # Which way the edge goes and how steep it usually is, from the points around each.
    cell = AROUND_MM / 2
    key = np.floor((points - points.min(0)) / cell).astype(int) + 1
    shape = tuple(key.max(0) + 2)
    close = np.abs(t) <= 0.75 + 1e-6

    def around(value: np.ndarray) -> np.ndarray:
        total = np.zeros((2, *shape))
        np.add.at(total[0], tuple(key.T), value)
        np.add.at(total[1], tuple(key.T), 1)
        a, b = (ndimage.uniform_filter(x, 3, mode="constant") for x in total)
        return (a / np.maximum(b, 1e-9))[tuple(key.T)]

    mean = around(slope[:, close].mean(1))
    usual = np.sqrt(np.maximum(around((slope[:, close] ** 2).mean(1)), 0))
    strength = np.sign(mean)[:, None] * slope / np.maximum(usual, 1e-9)[:, None]
    tolerance = max(TOLERANCE_MM, pixel)

    def share(moved: float) -> tuple[float, float]:
        window = np.abs(t - moved) <= WINDOW_MM + 1e-6
        part, at = strength[:, window], t[window] - moved
        found = part.argmax(1)
        real = part[np.arange(len(part)), found] >= MIN_STRENGTH
        off = np.abs(at[found])
        return float((real & (off <= tolerance + 1e-6)).mean()), (
            float(np.median(off[real])) if real.any() else float("nan")
        )

    here, offset = share(0.0)
    aside = np.mean([share(m)[0] for m in (-DISPLACED_MM, DISPLACED_MM)])
    return EdgeAgreement(len(points), here, float(aside), offset)


def limits() -> dict[str, float | int]:
    """For the record of a run."""
    return {
        "edge_tolerance_mm": TOLERANCE_MM,
        "edge_displaced_mm": DISPLACED_MM,
        "edge_window_mm": WINDOW_MM,
        "edge_min_strength": MIN_STRENGTH,
        "edge_margin": MARGIN,
        "edge_min_points": MIN_POINTS,
    }


def blur(image: Volume) -> Volume:
    """By one pixel within the slices, as the eye does."""
    spacing = np.array(image.spacing)
    pixel = float(np.sort(spacing)[1])
    sigma = np.where(spacing > 1.5 * pixel, 0, pixel / spacing)
    return image.with_data(ndimage.gaussian_filter(image.data.astype(np.float32), sigma))


def check_edges(
    structure: str,
    model: EdgeAgreement | None,
    shown: EdgeAgreement | None,
    model_judged: EdgeAgreement | None = None,
    shown_judged: EdgeAgreement | None = None,
    kept: bool = False,
) -> GateResult:
    """The result for the report. ``*_judged``: on a series that had no part in the outline.
    ``kept``: the outline was not moved, so there is nothing to compare it with."""
    values = {}
    for name, got in (
        ("model_outline", model),
        ("shown_outline", shown),
        ("model_outline_second_series", model_judged),
        ("shown_outline_second_series", shown_judged),
    ):
        if got is not None:
            values[f"{name}_on_edge"] = round(got.on_edge, 4)
            values[f"{name}_displaced"] = round(got.displaced, 4)
    if shown is not None:
        values["edge_offset_mm"] = round(shown.offset_mm, 3) if shown.offset_mm == shown.offset_mm else None
        values["points"] = shown.points

    def result(outcome: Outcome, message: str) -> GateResult:
        return GateResult(
            gate=5,
            check="image_edges",
            kind="soft",
            outcome=outcome,
            structure=structure,
            message=message,
            values=values,
        )

    if shown is None:
        return result(Outcome.NOT_RUN, "Too little of the outline to compare with the edges of the image.")
    if kept:
        return result(
            Outcome.PASS,
            "The outline is the one the model gave. Its share on an edge of the image was measured.",
        )
    if model_judged is None or shown_judged is None:
        return result(
            Outcome.PASS,
            "The share of the outline on an edge of the image was measured, on the images it was drawn with.",
        )
    if shown_judged.on_edge < model_judged.on_edge - MARGIN:
        return result(
            Outcome.WARN, "In a second series the refined outline lies on an edge less often than the first outline."
        )
    return result(Outcome.PASS, "A second series shows its edges at the outline at least as often as before.")


def check_image_edges(
    image: Volume,
    model_labels: Volume,
    labels: Volume,
    outline: Volume,
    table: StructureTable,
    step_mm: float,
    judge: tuple[Volume, np.ndarray] | None = None,
    keep: Collection[int] = (),
) -> list[GateResult]:
    """One result per structure: the outline the model gave against the one the surface shows.

    ``judge``: the image of a second series, and the 4x4 from LPS here to LPS there.
    ``keep``: labels whose outline was not moved. Only the outline shown is measured then: the two
    are read with different care for steps, and the difference would look like a movement.
    """
    pictures = [(blur(image), np.eye(4))]
    if judge is not None:
        pictures.append((blur(judge[0]), judge[1]))

    def measure(value: int) -> GateResult:
        kept, nothing = value in keep, (np.zeros((0, 3)), np.zeros((0, 3)))
        outlines = (
            nothing if kept else outline_points(model_labels, value, step_mm=step_mm),
            outline_points(labels, value, outline),
        )
        got = []
        for picture, to in pictures:
            for points, normals in outlines:
                p, n = points @ to[:3, :3].T + to[:3, 3], normals @ to[:3, :3].T
                got.append(edge_agreement(picture, p, n, blurred=True) if len(p) else None)
        got += [None] * (4 - len(got))
        return check_edges(table.by_label(value).key, *got, kept=kept)

    return in_threads(measure, [int(v) for v in np.unique(labels.data) if v])
