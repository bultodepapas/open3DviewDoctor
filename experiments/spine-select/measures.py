"""Raw numbers of the judges, slice by slice. The decisions are in rules.py. Nothing here sees a truth.

``v10``: the statistic of spine-lab/v10/choose10.py, called and not copied.
``owned``: J7. The same cuts, profiles, peak and controls, but the slope along the outward normal keeps its sign, and
only a peak of the structure's own sign counts. That sign is read from the REFERENCE on that slice: median
intensity just outside minus just inside. It is the same yardstick for every candidate.
``regions``: J8. How well one threshold tells a thin shell outside the section from one inside: the area
under the ROC curve, turned so that the reference's own sign counts as right.
"""

from __future__ import annotations

import _paths  # noqa: F401
import numpy as np
from choose10 import DEPTH, measured
from round3_linecheck import (
    CONTROL_MM,
    PROFILE_MM,
    TOLERANCE_MM,
    _gradient,
    _peak,
    _sample,
    _segments,
)
from scipy import ndimage as nd
from subject import moved

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh
from trasluz.verify.image_edges import blur, edge_agreement, surface_points

REFERENCE = "v8"  #: the name choose10 gives the surface that is always eligible
BAND_MM = (0.75, 2.0)  #: where inside and outside of the reference are read for the sign
SHELLS_MM = (0.6, 1.0, 1.5)  #: depths of the shells tried on the development subjects
SHELL_START_MM = 0.15
#: A cut exactly through corners has no direction; every cut is moved by this share of a slice.
NUDGE = 1.7e-6


def v10(views: dict, image: Volume, matrix, thickness: float) -> dict:
    """{phase: {key: {"slices", "values": {tag: [[percentage points, mm] at each depth]}}}}"""
    return {phase: measured(views, image, matrix, thickness, phase) for phase in (0, 1)}


def cut(xyz, triangles, plane, pitch):
    """Points on the section, normals that point out of the body, and lengths."""
    uv, n, w = _sample(*_segments(xyz, triangles, plane + NUDGE), pitch)
    if len(w):
        spot = uv * pitch
        # Twice the area (divergence theorem); its sign says which way the orientation runs.
        if w @ ((spot - spot.mean(0)) * n).sum(1) < 0:
            n = -n
    return uv, n, w


def _read(frame, uv, n, offsets, pitch):
    at = uv[:, None, :] + np.asarray(offsets)[None, :, None] * (n / pitch)[:, None, :]
    return nd.map_coordinates(frame, at.transpose(2, 0, 1), order=1, mode="constant", cval=np.nan)


def contrast(frame, uv, n, pitch) -> float:
    """Median outside minus median inside, over their common spread. Signed; 0 when nothing can be read."""
    offsets = np.arange(BAND_MM[0], BAND_MM[1] + 0.01, 0.25)
    out, inside = (x[np.isfinite(x)] for x in (_read(frame, uv, n, s * offsets, pitch) for s in (1, -1)))
    if min(len(out), len(inside)) < 20:
        return 0.0
    a, b = np.median(out), np.median(inside)
    spread = 1.4826 * np.median(np.abs(np.concatenate([out - a, inside - b])))
    return float((a - b) / max(spread, 1e-6))


def owned_sums(gradient, threshold, uv, normal, weights, spacing, sign):
    """``round3_linecheck._profiles`` with the sign of the slope kept: (length, on edge, displaced)."""
    span = np.abs(normal / spacing) * PROFILE_MM[-1]
    valid = ((uv >= span) & (uv <= np.array(gradient.shape[1:]) - 1 - span)).all(1)
    uv, normal, w = uv[valid], normal[valid], weights[valid]
    if not len(w):
        return np.zeros(3)
    xy = uv[:, None, :] + PROFILE_MM[None, :, None] * (normal / spacing)[:, None, :]
    slope = sum(
        nd.map_coordinates(g, xy.transpose(2, 0, 1), order=1) * normal[:, i, None]
        for i, g in enumerate(gradient)
    )
    a, d, b = (_peak(sign * slope, s, threshold) for s in (-CONTROL_MM, 0, CONTROL_MM))
    shifted = 0.5 * (a <= TOLERANCE_MM) + 0.5 * (b <= TOLERANCE_MM)
    return np.array([w.sum(), w[d <= TOLERANCE_MM].sum(), w @ shifted])


def auc(inside: np.ndarray, outside: np.ndarray, wi: np.ndarray, wo: np.ndarray) -> float:
    """Weighted chance that a point outside is brighter than one inside, ties counting half."""
    value = np.concatenate([inside, outside])
    _, place = np.unique(value, return_inverse=True)
    n = place.max() + 1
    a = np.bincount(place[: len(inside)], wi, n)
    b = np.bincount(place[len(inside) :], wo, n)
    below = np.cumsum(a) - a
    return float((b * (below + a / 2)).sum() / (a.sum() * b.sum()))


def shells(frame, uv, n, w, pitch) -> list[float]:
    """AUC (brighter outside) for each depth of ``SHELLS_MM``."""
    offsets = np.arange(SHELL_START_MM, max(SHELLS_MM) + 0.01, 0.15)
    out, inside = _read(frame, uv, n, offsets, pitch), _read(frame, uv, n, -offsets, pitch)
    ok = np.isfinite(out).all(1) & np.isfinite(inside).all(1)
    if ok.sum() < 10:
        return [float("nan")] * len(SHELLS_MM)
    out, inside, w = out[ok], inside[ok], w[ok]
    result = []
    for depth in SHELLS_MM:
        use = offsets <= depth + 1e-6
        weight = np.repeat(w, use.sum())
        result.append(auc(inside[:, use].ravel(), out[:, use].ravel(), weight, weight))
    return result


def signed(views: dict, image: Volume, matrix, thickness: float, parts=("owned", "regions")) -> dict:
    """{key: {slice: {"contrast", tag: {"owned": [[length, on edge, displaced] per depth], "auc": [length, ...]}}}}

    Only slices that the reference crosses, and a tag is present only where every depth could be cut.
    """
    pitch, out, gradients = np.array(image.spacing[:2]), {}, {}
    for key in views[REFERENCE]:
        rows, index = {}, {}
        for tag, model in views.items():
            if key in model:
                index[tag] = image.patient_to_index(moved(matrix, model[key].points)), model[key].triangles
        z = index[REFERENCE][0][:, 2]
        for i in range(max(int(np.ceil(z.min())), 0), min(int(z.max()), image.shape[2] - 1) + 1):
            frame = image.data[:, :, i]
            first = cut(*index[REFERENCE], i, pitch)
            if not len(first[2]):
                continue
            ratio = contrast(frame, *first[:2], pitch)
            row, sign = {"contrast": round(ratio, 4)}, 1.0 if ratio >= 0 else -1.0
            if i not in gradients:
                gradients[i] = _gradient(frame, pitch)
            for tag, (xyz, triangles) in index.items():
                got = {}
                section = cut(xyz, triangles, i, pitch)
                if not len(section[2]):
                    continue
                if "regions" in parts:
                    got["auc"] = [round(float(section[2].sum()), 3), *(round(a, 5) for a in shells(frame, *section, pitch))]
                if "owned" in parts:
                    sums = []
                    for frac in DEPTH:
                        there = section if not frac else cut(xyz, triangles, i + frac * thickness / image.spacing[2], pitch)
                        if len(there[2]):
                            sums.append(owned_sums(*gradients[i], *there, pitch, sign).round(3).tolist())
                    if len(sums) == len(DEPTH):
                        got["owned"] = sums
                row[tag] = got
            rows[i] = row
        out[key] = rows
    return out


def edge_shares(views: dict, image: Volume, matrix) -> dict:
    """J3 and J5: ``verify/image_edges.py`` as a run uses it. {key: {tag: [on edge, displaced, points]}}"""
    picture, out = blur(image), {}
    for tag, model in views.items():
        for key, mesh in model.items():
            points, normals = surface_points(mesh)
            got = edge_agreement(picture, moved(matrix, points), normals @ matrix[:3, :3].T, blurred=True)
            if got is not None:
                out.setdefault(key, {})[tag] = [got.on_edge, got.displaced, got.points]
    return out


__all__ = ["REFERENCE", "TriangleMesh", "auc", "contrast", "cut", "edge_shares", "owned_sums", "shells", "signed", "v10"]
