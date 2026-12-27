"""Where the image's own edge lies near a contour of the model.

At points along the contour the image is read on a short line across it. The edge is the place with
the steepest change on that line. A place counts only if its change stands out from the noise of the
picture; elsewhere there is no edge to compare with, and the number of such places is part of the
answer.

A cluttered picture has an edge near any line. So every result carries ``by_chance``: what the same
contour finds when it is moved aside. A distance that is no better than that says nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from .section import Rim

#: An edge has to be this many times the usual change of the picture.
STANDS_OUT = 2.0


@dataclass(frozen=True)
class Edges:
    offset_mm: np.ndarray
    """From the contour to the image's edge, positive outside the model. NaN: no edge there."""
    strength: np.ndarray
    """Change of the grey value per mm at the edge, signed: positive when it rises outwards."""

    @property
    def found(self) -> np.ndarray:
        return np.isfinite(self.offset_mm)


def usual_change(image: np.ndarray, pitch: np.ndarray, blur_px: float = 0.7) -> float:
    """The noise of the picture: the median change per mm where the picture is not empty."""
    smooth = ndimage.gaussian_filter(image.astype(np.float32), blur_px)
    slope = np.hypot(*np.gradient(smooth, *map(float, pitch)))
    held = slope[slope > 0]
    return float(np.median(held)) if len(held) else 0.0


def edges_near(
    image: np.ndarray,
    pitch: np.ndarray,
    rim: Rim,
    reach_mm: float,
    *,
    blur_px: float = 0.7,
    rises: int = 0,
    stands_out: float = STANDS_OUT,
) -> Edges:
    """The steepest place within ``reach_mm`` on either side of each point of the contour.

    ``rises``: +1 if the grey value must rise outwards, -1 if it must fall, 0 for either.
    """
    if not len(rim.spots):
        return Edges(np.zeros(0), np.zeros(0))
    step = float(np.min(pitch)) / 4
    count = int(np.ceil(reach_mm / step))
    at = np.arange(-count - 1, count + 2) * step
    line = rim.spots[:, None] + at[None, :, None] * rim.outward[:, None] / pitch
    smooth = ndimage.gaussian_filter(image.astype(np.float32), blur_px)
    value = ndimage.map_coordinates(
        smooth, line.reshape(-1, 2).T, order=3, mode="nearest"
    ).reshape(len(line), -1)
    outside = (line < 0) | (line > np.array(image.shape) - 1)
    value[outside.any(axis=2)] = np.nan
    slope = (value[:, 2:] - value[:, :-2]) / (2 * step)
    middle = at[1:-1]
    size = np.abs(slope) if rises == 0 else np.maximum(rises * slope, 0)
    size = np.where(np.isfinite(size), size, 0)
    # A steep place at the very end of the line belongs to something further away.
    peak = np.zeros_like(size, dtype=bool)
    peak[:, 1:-1] = (size[:, 1:-1] >= size[:, :-2]) & (size[:, 1:-1] >= size[:, 2:])
    best = np.where(peak, size, 0).argmax(axis=1)
    row = np.arange(len(size))
    top = size[row, best]
    ok = peak[row, best] & (top > stands_out * usual_change(image, pitch, blur_px))
    a, b, c = (size[row, np.clip(best + n, 0, size.shape[1] - 1)] for n in (-1, 0, 1))
    bend = a - 2 * b + c
    fine = np.where(np.abs(bend) > 1e-12, 0.5 * (a - c) / np.where(bend == 0, 1, bend), 0.0)
    offset = middle[best] + np.clip(fine, -0.5, 0.5) * step
    return Edges(np.where(ok, offset, np.nan), np.where(ok, slope[row, best], np.nan))


def shift_of(edges: Edges, rim: Rim) -> np.ndarray:
    """The one movement within the slice, in mm along (row, column), that best explains the offsets.

    A person who moved between two series shifts every contour alike. Growth is left out of it.
    """
    ok = edges.found
    if ok.sum() < 12:
        return np.full(2, np.nan)
    rows = np.column_stack([rim.outward[ok], np.ones(ok.sum())])
    d = edges.offset_mm[ok]
    weight = np.ones(len(d))
    for _ in range(8):
        found, *_ = np.linalg.lstsq(rows * weight[:, None], d * weight, rcond=None)
        rest = np.abs(d - rows @ found)
        weight = 1 / np.sqrt(np.maximum(rest, 0.1))
    return found[:2]


def numbers(edges: Edges, chance: list[Edges] | None = None) -> dict[str, float | int | None]:
    """Distances from the contour to the image's edges, in mm."""
    ok = edges.found
    size = np.abs(edges.offset_mm[ok])
    out: dict[str, float | int | None] = {
        "places": len(ok),
        "edge_found_pct": 100 * float(ok.mean()) if len(ok) else 0.0,
        "edge_mean_mm": float(size.mean()) if len(size) else None,
        "edge_median_mm": float(np.median(size)) if len(size) else None,
        "edge_p95_mm": float(np.percentile(size, 95)) if len(size) else None,
        "edge_bias_mm": float(edges.offset_mm[ok].mean()) if len(size) else None,
    }
    if chance:
        by = np.concatenate([np.abs(c.offset_mm[c.found]) for c in chance])
        out["edge_mean_by_chance_mm"] = float(by.mean()) if len(by) else None
        out["edge_found_by_chance_pct"] = 100 * float(
            np.mean([c.found.mean() if len(c.found) else 0.0 for c in chance])
        )
    return out


def moved(rim: Rim, by_mm: tuple[float, float], pitch: np.ndarray) -> Rim:
    return Rim(rim.spots + np.asarray(by_mm) / pitch, rim.outward, rim.each_mm)


def by_chance(
    image: np.ndarray, pitch: np.ndarray, rim: Rim, reach_mm: float, **more
) -> list[Edges]:
    """The same contour moved aside by three reaches in four directions."""
    d = 3 * reach_mm
    ways = ((d, 0), (-d, 0), (0, d), (0, -d))
    return [edges_near(image, pitch, moved(rim, w, pitch), reach_mm, **more) for w in ways]
