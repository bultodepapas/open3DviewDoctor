"""Profile single and opposite-step explanations on the same acquired grid."""

from functools import lru_cache

import numpy as np
from profile_fit import transition

# Distances in the origin normal frame relative to the free-width fit.
STEP = 0.15
GRID = STEP * np.arange(-13, 14)
BINS = 0.05 * np.arange(-130, 131)
LEFT, RIGHT = np.triu_indices(len(GRID), k=3)
USE = (RIGHT - LEFT <= 6) & (np.abs(GRID[LEFT] + GRID[RIGHT]) <= 2.7)
LEFT, RIGHT = LEFT[USE], RIGHT[USE]
SCALES = np.array([0.70, 1.0, 1.30, 1.65, 2.1])
FEATURES = 6


@lru_cache(maxsize=80)
def atoms(i, j):
    x = BINS[:, None, None] - GRID
    h = transition(x, (i / 10) * SCALES[:, None], j / 10)
    # Gram terms, projections and cross terms for pairs on the same scale.
    return h.reshape(len(BINS), -1), np.concatenate(
        [(h * h).reshape(len(BINS), -1), (h[:, :3, LEFT] * h[:, :3, RIGHT]).reshape(len(BINS), -1)],
        axis=1,
    )


def profile(s, t, r, y, valid, width, half, noise, d):
    """Minimize over the nuisance plane, then solve each constrained 2-column fit."""
    n = len(d)
    w = valid * np.exp(-0.5 * (t / 1.20) ** 2)
    x = np.stack((np.ones_like(s), s, t), -1)
    xtw = x.transpose(0, 2, 1) * w[:, None]
    gram = xtw @ x
    # The slope penalty bounds how much a fitted ramp can absorb an adjacent transition.
    gram[:, 1, 1] += 12.0
    inv = np.linalg.pinv(gram, hermitian=True, rcond=1e-10)
    centered = (y - (w * y).sum(1, keepdims=True) / w.sum(1, keepdims=True)) / noise
    residual = centered - (x @ (inv @ xtw @ centered[..., None]))[:, :, 0]
    total = (w * residual * centered).sum(1)
    idx = np.rint((r - d[:, None]) / 0.05).astype(int).clip(-130, 130) + 130
    idx += (np.arange(n) * len(BINS))[:, None]

    def group(v):
        return np.bincount(idx.ravel(), weights=v.ravel(), minlength=n * len(BINS)).reshape(n, -1)

    m = np.stack([group(v) for v in (w, w * s, w * t, w * residual)], axis=1)
    code = np.maximum(np.rint(width * 10).astype(int), 3) * 1000 + np.rint(half * 10).astype(int)
    out = np.zeros((n, FEATURES))
    for k in np.unique(code):
        ids = np.flatnonzero(code == k)
        h, h2 = atoms(*divmod(int(k), 1000))
        sums = m[ids] @ h
        second = m[ids, 0] @ h2
        vec = sums[:, :3]
        hat = inv[ids] @ vec
        dim = (len(ids), len(SCALES), len(GRID))
        g = np.maximum(second[:, : h.shape[1]] - (vec * hat).sum(1), 1e-9).reshape(dim)
        proj = sums[:, 3].reshape(dim)
        gain = proj**2 / g
        one = np.where(np.abs(GRID) <= 0.61, gain, -np.inf)
        best = one.max(axis=(1, 2))
        scale = np.maximum(1, (total[ids] - best) / np.maximum(w[ids].sum(1) - 5, 1))
        # For a pair h_L,h_R, use a*(h_L-rho*h_R) or its reflection.
        # After projecting out a, extrema in rho are the interior stationary
        # point and the two ratio bounds. Test the admissible stationary point
        # clipped to the interval and both endpoints.
        v = vec.reshape(len(ids), 3, *dim[1:])[:, :, :3]
        z = hat.reshape(len(ids), 3, *dim[1:])[:, :, :3]
        cross = second[:, h.shape[1] :].reshape(len(ids), 3, -1) - (
            v[:, :, :, LEFT] * z[:, :, :, RIGHT]
        ).sum(1)
        for j, (strong, weak) in enumerate(((LEFT, RIGHT), (RIGHT, LEFT))):
            a, b = g[:, :3, strong], g[:, :3, weak]
            p, q = proj[:, :3, strong], proj[:, :3, weak]
            denom = p * b - q * cross
            opt = np.divide(
                p * cross - q * a, denom, out=np.zeros_like(p), where=np.abs(denom) > 1e-9
            )
            valid_pair = (np.abs(GRID[strong]) <= 1.06) & (np.abs(GRID[weak]) >= 0.44)
            pair = np.zeros_like(p)
            for rho in (0.34, 0.84, opt.clip(0.34, 0.84)):
                norm = a - 2 * rho * cross + rho * rho * b
                val = (p - rho * q) ** 2 / np.maximum(norm, 1e-9)
                pair = np.maximum(pair, np.where(valid_pair & (norm > 1.0e-6), val, 0))
            best_pair = pair.max(axis=(1, 2))
            out[ids, j] = (best_pair - best) / scale
            ix = pair.reshape(len(ids), -1).argmax(1) % len(strong)
            out[ids, 2 + j] = d[ids] + GRID[weak[ix]]
        mass = np.exp((one - best[:, None, None]) / (2 * scale[:, None, None])).sum(1)
        mass /= mass.sum(1, keepdims=True)
        mu = mass @ GRID
        out[ids, 4] = d[ids] + mu
        out[ids, 5] = np.sqrt(np.maximum(0, mass @ (GRID**2) - mu**2))
    return out


def inspect(view, points, normal, curvature, extra, use):
    """Gather disjoint central and flank footprints once for the robust refit."""
    result = np.zeros((len(points), FEATURES))
    ids = np.flatnonzero(use)
    if not len(ids):
        return result
    im = view.image
    n = normal @ im.direction
    q = im.patient_to_index(points)
    pitch = np.array(im.spacing[:2])
    p = np.linalg.norm(n[:, :2], axis=1)
    k = np.rint(q[:, 2]).astype(int)
    dz = (k - q[:, 2]) * im.spacing[2]
    if view.noise <= 0 or np.any(
        (p[ids] < 0.70)
        | (np.abs(dz[ids]) > view.thickness / 2)
        | (k[ids] < 0)
        | (k[ids] >= im.shape[2])
    ):
        raise ValueError("Unavailable physical footprint")
    radius = np.ceil(np.hypot((5.2 + view.thickness / 2) / 0.70, 2.1) / pitch + 0.5).astype(int)
    ix, iy = (
        a.ravel() for a in np.meshgrid(*(np.arange(-v, v + 1) for v in radius), indexing="ij")
    )
    for start in range(0, len(ids), 256):
        idx = ids[start : start + 256]
        x = np.rint(q[idx, 0, None]).astype(int) + ix
        y = np.rint(q[idx, 1, None]).astype(int) + iy
        dx = (x - q[idx, 0, None]) * pitch[0]
        dy = (y - q[idx, 1, None]) * pitch[1]
        s = dx * n[idx, 0, None] + dy * n[idx, 1, None] + (dz[idx] * n[idx, 2])[:, None]
        t = (dy * n[idx, 0, None] - dx * n[idx, 1, None]) / p[idx, None]
        inside = (np.abs(s) <= 3.6) & (np.abs(t) <= 2.1)
        inside |= (np.abs(s) >= 3.8) & (np.abs(s) <= 5.2) & (np.abs(t) <= 1.65)
        row, col = np.nonzero(inside)
        xx, yy = x[row, col], y[row, col]
        size = inside.sum(1)
        if np.any(size < 22) or np.any(
            (xx < 0) | (xx >= im.shape[0]) | (yy < 0) | (yy >= im.shape[1])
        ):
            raise ValueError("Incomplete profile")
        slot = np.arange(len(row)) - np.repeat(np.cumsum(size) - size, size)
        v = idx[row]
        u = s[row, col]
        lateral = (
            dx[row, col] ** 2
            + dy[row, col] ** 2
            + dz[v] ** 2
            - u**2
            + p[v] ** 2 * view.thickness**2 / 12
        )
        group = np.zeros((4, len(idx), int(size.max())))
        group[:, row, slot] = np.stack(
            (u, t[row, col], u + 0.5 * curvature[v] * lateral, im.data[xx, yy, k[v]])
        )
        result[idx] = profile(
            *group,
            np.arange(group.shape[2]) < size[:, None],
            np.linalg.norm(n[idx, :2] * pitch * 0.80, axis=1),
            np.abs(n[idx, 2]) * view.thickness / 2,
            view.noise,
            extra[idx, 1],
        )
    if not np.isfinite(result).all():
        raise ValueError("Invalid competing models")
    return result
