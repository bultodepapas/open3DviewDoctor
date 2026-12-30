"""Predict a pair of image patches from a fixed 3D direction and finite slice depths.

This is a conditional test of a drawing, never a tissue classifier. The nuisance
parameters stay internal. No surface or path can be moved by this module.
"""

from dataclasses import dataclass

import numpy as np

# Product quadrature. Two points integrate the second moment of a pixel exactly.
DEPTH, WEIGHT = np.polynomial.legendre.leggauss(5)
OFFSETS = np.array([[-1, -1], [1, -1], [-1, 1], [1, 1]]) / np.sqrt(12)
WIDTHS = np.geomspace(0.45, 1.58, 15)


@dataclass(frozen=True)
class Plane:
    pixels: np.ndarray
    uv: np.ndarray
    pitch: np.ndarray
    axes: np.ndarray  # rows are physical unit u, v and slice normal
    thickness: float


@dataclass(frozen=True)
class Fit:
    reason: str
    shift: np.ndarray
    score: np.ndarray
    information: np.ndarray
    prediction: np.ndarray
    region: np.ndarray


def frame(direction):
    d = np.array(direction, dtype=float)
    if d.shape != (3,) or not np.isfinite(d).all() or np.linalg.norm(d) < 1e-8:
        raise ValueError("Invalid tangent")
    d /= np.linalg.norm(d)
    u = np.cross(d, np.eye(3)[np.abs(d).argmin()])
    u /= np.linalg.norm(u)
    return np.stack([u, np.cross(d, u)])


def geometry(plane, basis):
    im = np.asarray(plane.pixels)
    pitch = np.asarray(plane.pitch, dtype=float)
    uv = np.asarray(plane.uv, dtype=float)
    axes = np.asarray(plane.axes, dtype=float)
    if (
        im.ndim != 2
        or im.dtype != np.uint8
        or pitch.shape != (2,)
        or uv.shape != (2,)
        or not np.isfinite([pitch, uv]).all()
        or np.any(pitch <= 0)
        or axes.shape != (3, 3)
        or not np.allclose(axes @ axes.T, np.eye(3), atol=1e-5, rtol=0)
        or not np.isfinite(plane.thickness)
        or plane.thickness <= 0
    ):
        raise ValueError("Invalid sampling geometry")
    if (
        np.min(np.minimum(uv, np.array(im.shape[::-1]) - uv) * pitch) < 4
        or abs(axes[2] @ np.cross(*basis)) < 0.45
        or plane.thickness > 6
    ):
        return None
    grid = np.indices(im.shape)[::-1].reshape(2, -1).T
    xy = (grid + 0.5 - uv) * pitch
    keep = (xy**2).sum(1) <= 16
    xy = xy[keep]
    tile = (grid[keep] // 2) % 2
    fold = tile[:, 0] + 2 * tile[:, 1]
    if len(xy) < 56 or np.bincount(fold, minlength=4).min() < 8:
        return None
    transform = axes @ basis.T
    samples = (xy[:, None, :] + OFFSETS * pitch) @ transform[:2]
    dz = DEPTH[:, None] * plane.thickness * transform[2] / 2
    points = (samples[:, :, None, :] + dz).reshape(len(xy), -1, 2)
    return keep, xy, fold, points


def integrals(points, centre, width):
    """Integrated deficit, shift, radial and quadrupole terms in the common normal frame."""
    u, v = np.moveaxis((points - centre) / width, 2, 0)
    radius = u * u + v * v
    w = np.exp(-0.5 * radius) * np.tile(WEIGHT / 8, 4)
    return np.column_stack([(w * t).sum(1) for t in (1, u, v, radius, u * u - v * v, 2 * u * v)])


def solve(points, background, y, train):
    """Variable projection followed by small Gauss-Newton updates in log width."""
    B = background[train]
    if np.linalg.matrix_rank(B) < 3:
        return None
    proj = np.linalg.pinv(B)
    y0 = y[train] - B @ (proj @ y[train])
    radius = (points[train] ** 2).sum(2)
    # Use a sparse bank for initialization only.
    raw = np.exp(-0.5 * radius[:, :, None] / WIDTHS[::2] ** 2)
    bank = np.einsum("ijk,j->ik", raw, np.tile(WEIGHT / 8, 4))
    bank -= B @ (proj @ bank)
    loss = (y0 @ bank) / np.maximum(1.0e-10, np.linalg.norm(bank, axis=0))
    width = WIDTHS[::2][loss.argmax()]
    centre = np.zeros(2)
    for step in range(6):
        g = integrals(points, centre, width)
        X = np.column_stack([background, g[:, 0]])
        beta = np.linalg.lstsq(X[train], y[train], rcond=None)[0]
        if beta[-1] < 0.055:
            return None
        predicted = X @ beta
        if step == 5:
            break
        design = np.column_stack([X, g[:, 1:4]])
        correction = (
            np.linalg.lstsq(design[train], y[train] - predicted[train], rcond=None)[0][-3:]
            / beta[-1]
        )
        centre += width * np.clip(correction[:2], -0.45, 0.45)
        width *= np.exp(np.clip(correction[2], -0.25, 0.25))
        if not 0.36 <= width <= 1.8 or np.linalg.norm(centre) > 0.75:
            return None
    return predicted, centre, g, beta[-1]


def fit(plane, basis):
    geometry_data = geometry(plane, basis)
    if geometry_data is None:
        return None
    keep, xy, fold, points = geometry_data
    background = np.c_[np.ones(len(xy)), xy]
    y = 1 - plane.pixels.ravel()[keep].astype(float) / 255
    pred = np.empty_like(y)
    null = np.empty_like(y)
    for k in range(4):
        train = fold != k
        result = solve(points, background, y, train)
        if result is None:
            return None
        pred[~train] = result[0][~train]
        null[~train] = (
            background[~train] @ np.linalg.lstsq(background[train], y[train], rcond=None)[0]
        )
    full = solve(points, background, y, np.ones(len(y), bool))
    if full is None:
        return None
    fitted, shift, g, depth = full
    # Remove from the angular terms all first-order variation explainable by
    # brightness, local slope, amplitude, translation and isotropic width.
    nuisance = np.column_stack([background, g[:, :4]])
    harmonic = depth * g[:, 4:]
    orth = harmonic - nuisance @ np.linalg.lstsq(nuisance, harmonic, rcond=None)[0]
    residual = y - fitted
    variance = max(residual @ residual / (len(y) - 7), 0.012**2)
    info = orth.T @ orth / variance
    score = orth.T @ residual / variance
    base = ((y - null) ** 2).sum()
    reason = "fits"
    if np.linalg.norm(shift) > 0.5:
        reason = "offset"
    elif (
        base < len(y) * 0.025**2
        or ((y - pred) ** 2).sum() > 0.58 * base
        or np.linalg.eigvalsh(info).min() < 50
    ):
        reason = "weak"
    return Fit(reason, shift, score, info, 1 - pred, keep.reshape(plane.pixels.shape))


def evaluate(planes, direction):
    if len(planes) != 2:
        raise ValueError("Two crops required")
    basis = frame(direction)
    fits = [fit(plane, basis) for plane in planes]
    if any(f is None for f in fits):
        return "unresolved", fits
    a, b = fits
    if any(f.reason != "fits" for f in fits):
        return "unresolved", fits
    if np.linalg.norm(a.shift - b.shift) > 0.37:
        return "mismatch", fits
    # A common angular residual across both images is more informative than
    # either image alone. Also veto a very strong violation in one image.
    score = a.score + b.score
    info = a.information + b.information
    pooled = score @ np.linalg.solve(info, score)
    separate = max(f.score @ np.linalg.solve(f.information, f.score) for f in fits)
    if pooled > 8.0 or separate > 12.0:
        return "widening", fits
    return "compatible", fits


def consensus(rows, centre, *, bound=True):
    """A pair must stand on its own. Adjacent pairs can only veto it.

    Each row has a unitless tangent direction, provisional state and two fits.
    Transport harmonics to the middle normal frame by minimal rotation.
    """
    if not 0 <= centre < len(rows) or len(rows) > 3:
        raise ValueError("Expected at most three pairs")
    axis, state, fits = rows[centre]
    if state != "compatible":
        return state
    own_score = sum(f.score for f in fits)
    own_info = sum(f.information for f in fits)
    if bound and envelope(own_score, own_info) > 0.072:
        return "uncertain"
    if len(rows) != 3 or centre != 1:
        return state
    info = own_info.copy()
    score = own_score.copy()
    for i in (0, 2):
        tangent, label, other = rows[i]
        if label not in ("compatible", "widening"):
            return state
        transform = transport(tangent, axis)
        if transform is None:
            return state
        score += transform @ sum(f.score for f in other)
        info += transform @ sum(f.information for f in other) @ transform.T
    if score @ np.linalg.solve(info, score) > 9.0 or envelope(score, info) > 0.056:
        return "persistent"
    return state


def envelope(score, info):
    """Estimated angular amplitude plus a worst-direction noise allowance."""
    return np.linalg.norm(np.linalg.solve(info, score)) + 0.85 / np.sqrt(
        np.linalg.eigvalsh(info)[0]
    )


def transport(start, end):
    a, b = frame(start), frame(end)
    u, v = np.cross(*a), np.cross(*b)
    c = u @ v
    if c < np.cos(np.pi / 6):
        return None
    # Rodrigues rotation R = I + K + K²/(1+c), applied to the first normal.
    w = np.cross(u, v)
    rotated = a[0] + np.cross(w, a[0]) + np.cross(w, np.cross(w, a[0])) / (1 + c)
    x, y = b @ rotated
    # Traceless second moments rotate by twice the frame angle.
    return np.array([[x * x - y * y, -2 * x * y], [2 * x * y, x * x - y * y]])
