"""Fresh native-grid edge fits with two different slice sensitivity profiles."""

from functools import lru_cache

import numpy as np
from scipy.special import ndtr

GRID = np.linspace(-1.6, 1.6, 33)
BINS = np.arange(-120, 121) * 0.05
# Per slice profile: fitted relative offset, signed step / noise, partial R2,
# drift / step, location spread, signed support versus a free ramp, and outer contrast / step.
N_FEATURES = 7


def box_step(x, b, a):
    """Convolve a Gaussian CDF with a uniform through-slice exposure [-a,a]."""
    if b <= 0 or a < 0:
        raise ValueError("Invalid blur")
    if a < 1e-6 * b:
        return ndtr(x / b)

    def integral(v):
        z = v / b
        return v * ndtr(z) + b * np.exp(-0.5 * z * z) / np.sqrt(2 * np.pi)

    return np.clip((integral(x + a) - integral(x - a)) / (2 * a), 0, 1)


@lru_cache(maxsize=256)
def atoms(i, j):
    b, a = i / 10, j / 10
    x = BINS[:, None] - GRID
    table = np.column_stack((box_step(x, b, a), ndtr(x / np.hypot(b, 2 * a / 2.355))))
    return table, table * table


def project(s, t, r, y, valid, b, a, noise):
    """Remove a local affine plane using the same weights for the data and both templates."""
    w = valid * np.exp(-0.5 * (t / 1.20) ** 2)
    x = np.stack((np.ones_like(s), s, t), axis=-1)
    xtw = x.transpose(0, 2, 1) * w[:, None]
    gram = xtw @ x
    full = np.linalg.pinv(gram, hermitian=True, rcond=1e-10)
    beta = full @ xtw @ y[:, :, None]
    original = y - (x @ beta)[:, :, 0]
    # Penalize fast additive drift along the normal. Separately test against the
    # unpenalized plane so linear ramps cannot win solely because of this penalty.
    ridge = 0.65 * gram[:, 1, 1]
    gram[:, 1, 1] += ridge
    inv = np.linalg.pinv(gram, hermitian=True, rcond=1e-10)
    coef = inv @ xtw @ y[:, :, None]
    residual = y - (x @ coef)[:, :, 0]
    total = (w * residual**2).sum(1) + ridge * coef[:, 1, 0] ** 2
    # Only compress the nonlinear basis. The affine nuisance terms use native coordinates.
    idx = np.clip(np.rint(r / 0.05).astype(int) + 120, 0, len(BINS) - 1)
    idx += (np.arange(len(y)) * len(BINS))[:, None]

    def grouped(v):
        return np.bincount(idx.ravel(), weights=v.ravel(), minlength=len(y) * len(BINS)).reshape(
            len(y), -1
        )

    moments = np.stack([grouped(v) for v in (w, w * s, w * t, w * residual, w * original)], axis=1)
    out = np.zeros((len(y), 2, N_FEATURES - 1))
    ids = np.maximum(np.rint(10 * b).astype(int), 3) * 1000 + np.rint(10 * a).astype(int)
    for key in np.unique(ids):
        select = np.flatnonzero(ids == key)
        h, h2 = atoms(*divmod(int(key), 1000))
        m = moments[select]
        products = m @ h
        hx = products[:, :3]
        plane = inv[select] @ hx
        ss = m[:, 0] @ h2 - (hx * plane).sum(1)
        proj = products[:, 3]
        energy = proj**2 / np.maximum(ss, 1e-9)
        energy[ss <= 1e-7] = 0
        e = energy.reshape(len(select), 2, -1)
        peak = np.argmax(e, axis=2)
        rows = np.arange(len(select))[:, None]
        col = peak + len(GRID) * np.arange(2)
        best = energy[rows, col]
        amp = proj[rows, col] / np.maximum(ss[rows, col], 1e-9)
        slope = coef[select, 1, 0, None] - amp * plane[:, 1][rows, col]
        flank = 6 * np.abs(slope) / np.maximum(np.abs(amp), 1e-9)
        quality = best / np.maximum(total[select, None], 1e-10)
        std2 = np.maximum(
            noise**2, (total[select, None] - best) / np.maximum(w[select].sum(1)[:, None] - 4, 1)
        )
        logp = (e - best[:, :, None]) / (2 * std2[:, :, None])
        density = np.exp(logp)
        density /= density.sum(2, keepdims=True)
        mu = density @ GRID
        sd = np.sqrt(np.maximum(density @ (GRID**2) - mu**2, 0))
        inside = (peak > 0) & (peak < len(GRID) - 1)
        full_ss = m[:, 0] @ h2 - (hx * (full[select] @ hx)).sum(1)
        support = (
            products[:, 4][rows, col]
            * np.sign(amp)
            / (noise * np.sqrt(np.maximum(full_ss[rows, col], 1e-9)))
        )
        result = np.stack((mu, amp / noise, quality, flank, sd, support), axis=2)
        out[select] = np.where(inside[:, :, None], result, 0)
    return out


def read(view, points, normals, curvature, fixed):
    """Use each native pixel at most once in each local patch. Never interpolate through a gap."""
    im = view.image
    result = np.zeros((len(points), 2, N_FEATURES))
    if view.scale <= 0 or view.noise <= 0:
        return result
    n = normals @ im.direction
    p = np.linalg.norm(n[:, :2], axis=1)
    pitch = np.array(im.spacing[:2])
    q = im.patient_to_index(points)
    z = np.rint(q[:, 2]).astype(int)
    dz = (z - q[:, 2]) * im.spacing[2]
    use = np.flatnonzero(
        ~fixed & (p >= 0.70) & (np.abs(dz) <= view.thickness / 2) & (z >= 0) & (z < im.shape[2])
    )
    radius = np.ceil(np.hypot((5.2 + view.thickness / 2) / 0.70, 2.1) / pitch + 0.5).astype(int)
    ix, iy = (
        v.reshape(1, -1)
        for v in np.meshgrid(*(np.arange(-r, r + 1) for r in radius), indexing="ij")
    )
    width = np.linalg.norm(n[:, :2] * pitch * 0.80, axis=1)
    half = np.abs(n[:, 2]) * view.thickness / 2
    for start in range(0, len(use), 256):
        ids = use[start : start + 256]
        x = np.rint(q[ids, 0, None]).astype(int) + ix
        y = np.rint(q[ids, 1, None]).astype(int) + iy
        dx = (x - q[ids, 0, None]) * pitch[0]
        dy = (y - q[ids, 1, None]) * pitch[1]
        s = dx * n[ids, 0, None] + dy * n[ids, 1, None] + (dz[ids] * n[ids, 2])[:, None]
        t = (dy * n[ids, 0, None] - dx * n[ids, 1, None]) / p[ids, None]
        inside = (np.abs(s) <= 3.6) & (np.abs(t) <= 2.1)
        out = (x < 0) | (x >= im.shape[0]) | (y < 0) | (y >= im.shape[1])
        # Two disjoint sets of native pixels outside the regression patch.
        flanks = (np.abs(s) >= 3.8) & (np.abs(s) <= 5.2) & (np.abs(t) <= 1.65)
        left, right = flanks & (s < 0), flanks & (s > 0)
        good = (
            ~((inside | flanks) & out).any(1)
            & (inside.sum(1) >= 22)
            & (left.sum(1) >= 3)
            & (right.sum(1) >= 3)
        )
        if not good.any():
            continue
        chosen = ids[good]
        row, col = np.nonzero(good[:, None] & inside)
        lens = inside[good].sum(1)
        position = np.arange(len(row)) - np.repeat(np.cumsum(lens) - lens, lens)
        target = np.repeat(np.arange(len(chosen)), lens), position
        size = len(chosen), int(lens.max())

        def pack(v, size=size, target=target):
            data = np.zeros(size)
            data[target] = v
            return data

        rr = ids[row]
        u = s[row, col]
        lateral = dx[row, col] ** 2 + dy[row, col] ** 2 + dz[rr] ** 2 - u**2
        lateral += p[rr] ** 2 * view.thickness**2 / 12
        r = u + 0.5 * curvature[rr] * lateral
        raw = im.data[x[row, col], y[row, col], z[rr]]
        fitted = project(
            pack(u),
            pack(t[row, col]),
            pack(r),
            pack(raw),
            np.arange(size[1]) < lens[:, None],
            width[chosen],
            half[chosen],
            view.noise,
        )
        outer = []
        for flank in (left, right):
            row, col = np.nonzero(flank & good[:, None])
            pixels = im.data[x[row, col], y[row, col], z[ids[row]]]
            weights = np.exp(-0.5 * (t[row, col] / 1.2) ** 2)
            total = np.bincount(row, weights * pixels, minlength=len(ids))[good]
            outer.append(total / np.bincount(row, weights, minlength=len(ids))[good])
        amp = fitted[:, :, 1] * view.noise
        result[chosen, :, :-1] = fitted
        result[chosen, :, -1] = np.divide(
            (outer[1] - outer[0])[:, None], amp, out=np.zeros_like(amp), where=np.abs(amp) > 1e-9
        )
    if not np.isfinite(result).all():
        raise ValueError("Invalid fit")
    return result
