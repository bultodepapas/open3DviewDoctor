"""Local inspection on the original slice, independent of the optimizer."""

import numpy as np
from scipy.ndimage import map_coordinates


def crossing(lines, centre, tangent, normal, step):
    rel = lines - centre
    lateral = rel @ tangent
    delta = lateral[:, 1] - lateral[:, 0]
    take = np.abs(delta) > 1e-10
    fraction = -lateral[take, 0] / delta[take]
    positions = rel[take] @ normal / step
    values = positions[:, 0] + fraction * (positions[:, 1] - positions[:, 0])
    keep = (fraction >= -1e-7) & (fraction <= 1 + 1e-7) & (np.abs(values) <= 20)
    return float(min(values[keep], key=abs)) if keep.any() else None


def trace(image, index, jump, before, after):
    """Scan normal to a changed contour in physical in-plane coordinates."""
    if jump is None or before is None or after is None or not len(after):
        return None
    spacing = np.asarray(image.spacing[:2])
    point = (np.array(jump[1:]) - 0.5) * spacing
    lines = after * spacing
    direction = lines[:, 1] - lines[:, 0]
    size = np.sum(direction**2, axis=1)
    fraction = ((point - lines[:, 0]) * direction).sum(1) / np.maximum(size, 1e-12)
    projected = lines[:, 0] + fraction.clip(0, 1)[:, None] * direction
    dist = np.linalg.norm(point - projected, axis=1)
    dist[size < 1e-12] = np.inf
    if not np.isfinite(dist).any():
        return None
    k = np.argmin(dist)
    centre = projected[k]
    tangent = direction[k] / np.sqrt(size[k])
    normal = np.array([-tangent[1], tangent[0]])
    if normal[np.argmax(np.abs(normal))] < 0:
        normal *= -1
    step = 0.5 * min(spacing)
    xy = centre + step * (
        np.arange(-20, 21)[:, None] * normal + 1.5 * np.arange(-2, 3)[:, None, None] * tangent
    )
    coords = xy / spacing
    if (coords < 0).any() or (coords > np.array(image.shape[:2]) - 1).any():
        return None
    signal = map_coordinates(
        image.data[:, :, index],
        np.moveaxis(coords, -1, 0),
        order=1,
        prefilter=False,
        output=float,
    )
    span = np.ptp(signal)
    relative = (signal - signal.min()) / span if span else np.full_like(signal, 0.5)
    return {
        "center": (centre / spacing + 0.5).tolist(),
        "vector": (step * normal / spacing).tolist(),
        "curves": np.percentile(relative, [25, 50, 75], axis=0).round(6).tolist(),
        "before": crossing(before * spacing, centre, tangent, normal, step),
        "after": 0,
    }
