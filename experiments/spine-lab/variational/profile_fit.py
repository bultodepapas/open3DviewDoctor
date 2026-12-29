"""Profile a competing transition and refine the width at the acquired pixels."""

import numpy as np
from scipy.special import ndtr

# Competing-step score, refined position, local standard error, in-plane width,
# original width, signed amplitude/noise, residual rms and relative drift.
FEATURES = 8
OFFSETS = np.array([-1.6, -1.2, -0.8, 0.8, 1.2, 1.6])


def transition(x, b, a, derivative=False):
    """Uniformly integrated CDF and derivatives w.r.t. position and log width."""
    a = np.where(a <= 1e-6 * b, 0.0, a)
    lo, hi = (x - a) / b, (x + a) / b
    f, g = ndtr(lo), ndtr(hi)
    p, q = (np.exp(-0.5 * u**2) / np.sqrt(2 * np.pi) for u in (lo, hi))
    span = np.maximum(2 * a, 1e-12)
    flat = a <= 1e-6 * b
    h = np.where(flat, f, b * ((hi * g + q) - (lo * f + p)) / span)
    if not derivative:
        return h
    return h, np.where(flat, -p / b, (f - g) / span), np.where(flat, -lo * p, b * (q - p) / span)


def linear(x, y, weight, penalty):
    xtw = x.transpose(0, 2, 1) * weight[:, None]
    h = xtw @ x
    diag = np.arange(h.shape[-1])
    h[:, diag, diag] += penalty + 1e-9
    influence = np.linalg.inv(h) @ xtw
    coef = (influence @ y[..., None])[..., 0]
    residual = y - (x @ coef[..., None])[..., 0]
    return coef, residual, influence


def fit(s, t, r, pixels, valid, width, half, noise, location):
    """Evaluate the extra signed score before allowing width to absorb a second edge."""
    w = valid * np.exp(-0.5 * (t / 1.2) ** 2)
    y = (pixels - (w * pixels).sum(1, keepdims=True) / w.sum(1, keepdims=True)) / noise
    b0, a = width[:, None], half[:, None]
    u = r - location[:, None]
    h = transition(u, b0, a)
    x = np.stack([np.ones_like(s), s, t, h], axis=-1)
    fit0, residual, inv = linear(x, y, w, 0.0)
    companions = transition(u[..., None] - OFFSETS, b0[..., None], a[..., None])
    complement = companions - x @ (inv @ companions)
    denominator = np.sqrt(np.maximum((w[..., None] * complement**2).sum(1), 1e-10))
    gain = ((w * residual)[:, None, :] @ complement)[:, 0] / denominator
    score = (-np.sign(fit0[:, 3, None]) * gain).max(1).clip(min=0)

    # Linearize around the current d and b. Derivative coefficients have units
    # A * delta_d and A * delta_log_b, where A is the signed step in noise units.
    d, b = location.copy(), b0.copy()
    weight = w
    for j in range(3):
        h, hd, hb = transition(r - d[:, None], b, a, True)
        x = np.stack([np.ones_like(s), s, t, h, hd, hb], axis=-1)
        penalty = np.array([0.0, 1.5, 0.0, 0.0, 0.08, 0.28])
        coef, res, influence = linear(x, y, weight, penalty)
        amp = coef[:, 3]
        scale = np.where(np.abs(amp) > 1, amp, np.where(amp >= 0, 1.0, -1.0))
        if j < 2:
            # Limit step size, use smooth robust weights on the next pass.
            d += np.clip(coef[:, 4] / scale, -0.22, 0.22)
            b *= np.exp(np.clip(coef[:, 5] / scale, -0.44, 0.44))[:, None]
            b = np.clip(b, 0.65 * b0, 2.35 * b0)
            weight = w / np.sqrt(1 + (res / 2.5) ** 2)

    # Linearized HC3 with a lower bound from the local noise proxy.
    leverage = (influence.transpose(0, 2, 1) * x).sum(2)
    error = res / np.maximum(1 - leverage, 0.12)
    derivative = influence[:, 4] / scale[:, None]
    variance = np.maximum((derivative**2).sum(1), ((derivative * error) ** 2).sum(1))
    spread = np.sqrt(variance + (coef[:, 4] / scale) ** 2)
    rms = np.sqrt((w * res**2).sum(1) / w.sum(1))
    return np.column_stack(
        [score, d, spread, b[:, 0], width, amp, rms, 6 * np.abs(coef[:, 1] / scale)]
    )


def refine(view, points, normal, curvature, raw, use):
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
        result[idx] = fit(
            *group,
            np.arange(group.shape[2]) < size[:, None],
            np.linalg.norm(n[idx, :2] * pitch * 0.80, axis=1),
            np.abs(n[idx, 2]) * view.thickness / 2,
            view.noise,
            raw[idx, 0, 0],
        )
    if not np.isfinite(result).all():
        raise ValueError("Invalid refined fits")
    return result
