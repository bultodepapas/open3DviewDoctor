"""Signed matched filters on native pixels, graph diffusion and location uncertainty."""

from dataclasses import dataclass
from itertools import combinations, product

import numpy as np
from conditional import dot, fit, preserve, supported_components
from elastic import Evidence, agree, frame
from scipy.sparse import csr_matrix, diags
from scipy.sparse.csgraph import connected_components
from scipy.special import ndtr
from stress_gray import neighbours

GRID = np.linspace(-1.8, 1.8, 25)
CAP = 0.20
ARMS = ("mixed", "pixel", "heat", "unsigned", "stable", "short")
BINS = np.arange(-64, 65) * 0.10


def transport(points, normals, edges, blocked):
    """Lazy graph walk without transport through a lock or across a sharp normal break."""
    i, j = edges.nonzero()
    cosine = dot(normals[i], normals[j])
    ok = ~blocked[i] & ~blocked[j] & (cosine > 0.8)
    i, j = i[ok], j[ok]
    diff = points[i] - points[j]
    square = dot(diff, diff)
    w = np.exp(-0.5 * square - 7 * (1 - cosine[ok]))
    pairs = csr_matrix((w, (i, j)), shape=edges.shape)
    d = pairs.sum(1).A1
    walk = diags(0.72 / np.maximum(1e-10, d)) @ pairs + diags(np.where(d > 0, 0.28, 1.0))
    num = np.bincount(i, weights=w * dot(diff, normals[i] - normals[j]), minlength=len(points))
    den = np.bincount(i, weights=w * square, minlength=len(points))
    curvature = np.clip(num / np.maximum(den, 1e-9), -0.20, 0.20)
    return walk, walk @ (walk @ curvature)


def project(s, t, y, corrected, valid, width, noise):
    """Eliminate an affine plane in exact pixel coordinates. Bin only the step argument."""
    count = len(s)
    w = np.exp(-0.5 * (t / 1.85) ** 2) * valid
    x = np.stack((np.ones_like(s), s, t), axis=-1)
    xtw = x.transpose(0, 2, 1) * w[:, None]
    gram = xtw @ x
    inv = np.linalg.pinv(gram, hermitian=True, rcond=1e-10)
    coeff = inv @ xtw @ y[:, :, None]
    residual = y - (x @ coeff)[:, :, 0]
    ss = np.sum(w * residual**2, axis=1)
    # Sufficient statistics in fine bins avoid a dense pixel by offset tensor.
    index = np.clip(np.rint(10 * corrected).astype(int) + 64, 0, len(BINS) - 1)
    index += (np.arange(count) * len(BINS))[:, None]

    def grouped(values):
        return np.bincount(index.ravel(), values.ravel(), minlength=count * len(BINS)).reshape(
            count, -1
        )

    moments = np.stack([grouped(v) for v in (w, s * w, t * w, residual * w)], axis=1)
    score = np.zeros((count, len(GRID)))
    blurred = np.maximum(3, np.rint(width * 10)).astype(int)
    for k in np.unique(blurred):
        ids = np.flatnonzero(blurred == k)
        h = ndtr((BINS[:, None] - GRID) / (k * 0.1))
        basis = moments[ids] @ h
        cross = basis[:, :3]
        energy = moments[ids, 0] @ (h * h) - (cross * (inv[ids] @ cross)).sum(1)
        corr = basis[:, 3] / np.sqrt(np.maximum(energy, 1e-10))
        rss = np.maximum(ss[ids] - np.max(corr * corr, axis=1), 0)
        std = np.maximum(noise, np.sqrt(rss / np.maximum(w[ids].sum(1) - 4, 1)))
        score[ids] = corr / np.maximum(std[:, None], 1e-10)
    return score


def native(view, mesh, normal, curvature, blocked):
    """Sample distinct pixels in the nearest physically intersecting plane."""
    image = view.image
    out = np.zeros((len(normal), len(GRID)))
    if view.scale <= 0 or view.noise <= 0:
        return out
    q = image.patient_to_index(mesh.points)
    n = normal @ image.direction
    p = np.linalg.norm(n[:, :2], axis=1)
    z = np.rint(q[:, 2]).astype(int)
    dz = (z - q[:, 2]) * image.spacing[2]
    use = np.flatnonzero(
        ~blocked
        & (p >= 0.68)
        & (np.abs(dz) <= view.thickness * 0.5)
        & (z >= 0)
        & (z < image.shape[2])
    )
    pitch = np.asarray(image.spacing[:2])
    sigma = np.r_[0.75 * pitch, view.thickness / np.sqrt(12)]
    # Bounding box for the entire rotated 8.4 x 5.6 mm projected patch.
    extent = np.hypot((4.2 + view.thickness * 0.5) / 0.68, 2.8)
    axes = [np.arange(-int(np.ceil(extent / h)), int(np.ceil(extent / h)) + 1) for h in pitch]
    ix, iy = (v.reshape(1, -1) for v in np.meshgrid(*axes, indexing="ij"))
    for i in range(0, len(use), 192):
        ids = use[i : i + 192]
        x = np.rint(q[ids, 0, None]).astype(int) + ix
        y = np.rint(q[ids, 1, None]).astype(int) + iy
        dx = (x - q[ids, 0, None]) * pitch[0]
        dy = (y - q[ids, 1, None]) * pitch[1]
        horizontal = n[ids, 0, None]
        vertical = n[ids, 1, None]
        s = dx * horizontal + dy * vertical + (n[ids, 2] * dz[ids])[:, None]
        t = (dy * horizontal - dx * vertical) / p[ids, None]
        patch = (np.abs(s) <= 4.2) & (np.abs(t) <= 2.8)
        outside = (x < 0) | (x >= image.shape[0]) | (y < 0) | (y >= image.shape[1])
        ok = ~np.any(patch & outside, axis=1) & (patch.sum(1) >= 24)
        if not ok.any():
            continue
        # Pack rows to their longest actual pixel list.
        row, col = np.nonzero(patch & ok[:, None])
        chosen = ids[ok]
        lens = patch[ok].sum(1)
        pos = np.arange(len(row)) - np.repeat(np.cumsum(lens) - lens, lens)
        target = np.repeat(np.arange(len(chosen)), lens), pos

        shape = (len(chosen), int(lens.max()))

        def pack(values, size=shape, target=target):
            a = np.zeros(size)
            a[target] = values
            return a

        offset = s[row, col]
        r2 = dx[row, col] ** 2 + dy[row, col] ** 2 + dz[ids[row]] ** 2 - offset**2
        corrected = offset + 0.5 * curvature[ids[row]] * r2
        pixels = image.data[x[row, col], y[row, col], z[ids[row]]]
        valid = np.arange(lens.max()) < lens[:, None]
        scores = project(
            pack(offset),
            pack(t[row, col]),
            pack(pixels),
            pack(corrected),
            valid,
            np.linalg.norm(n[chosen] * sigma, axis=1),
            view.noise,
        )
        # Out-of-band strong transitions belong to the previous pass.
        peak = np.max(np.abs(scores), axis=1)
        out[chosen] = scores * ((peak > 0) & (peak < 9.0))[:, None]
    return out


def diffuse(raw, walk, steps):
    result = raw.copy()
    mass = (np.any(raw, axis=1)).astype(float)
    for _ in range(steps):
        result = walk @ result
        mass = walk @ mass
    return result / np.maximum(mass[:, None], 0.45)


def moments(scores, precision):
    logw = 0.5 * (scores * precision) ** 2
    p = np.exp(logw - logw.max(axis=1, keepdims=True))
    p /= p.sum(axis=1, keepdims=True)
    mean = p @ GRID
    return mean, np.sqrt(np.maximum(p @ (GRID**2) - mean**2, 0))


@dataclass
class Estimate:
    vote: Evidence
    spread: np.ndarray
    sensitivity: np.ndarray
    polarity: np.ndarray


def estimate(raw, walk, method):
    smoothed = raw if method == "pixel" else diffuse(raw, walk, 4)
    mu, sd = moments(smoothed, 1 if method == "pixel" else 1.5)
    loc = np.argmax(np.abs(smoothed), axis=1)
    rows = np.arange(len(mu))
    peak = smoothed[rows, loc]
    central = raw[rows, loc] * np.sign(peak)
    if method in ("unsigned", "stable", "short"):
        other, _ = moments(diffuse(raw, walk, 1), 1.25)
        sensitivity = np.abs(other - mu)
    else:
        sensitivity = np.zeros_like(mu)
    accept = (
        (np.abs(peak) > 2.15)
        & (np.abs(peak) < 7.5)
        & (central > 1.15)
        & (sd < 0.52)
        & (np.abs(mu) < 1.45)
        & (sensitivity < 0.33)
    )
    wt = np.minimum(1, np.abs(peak) / 3.4) / (1 + (sd / 0.65) ** 2 + (sensitivity / 0.4) ** 2)
    return Estimate(
        Evidence(np.where(accept, mu, 0), np.where(accept, wt, 0)),
        sd,
        sensitivity,
        np.where(accept, np.sign(peak), 0).astype(np.int8),
    )


def uncertainty(estimates):
    """Within-view uncertainty plus between-view dispersion and scale sensitivity."""
    votes = [v.vote for v in estimates]
    agreed = agree(votes)
    s = sum(
        v.vote.weight * (v.spread**2 + (v.vote.shift - agreed.shift) ** 2 + v.sensitivity**2)
        for v in estimates
    )
    return np.where(agreed.weight > 0, np.sqrt(s / np.maximum(agreed.weight, 1e-10)), 0)


def coherent(edges, estimates, valid):
    """Find connected sites sharing the same two views and polarity within each."""
    use = np.zeros_like(valid)
    for a, b in combinations(estimates, 2):
        for u, v in product((-1, 1), repeat=2):
            mask = valid & (a.polarity == u) & (b.polarity == v)
            if mask.sum() < 28:
                continue
            _, component = connected_components(edges[mask][:, mask], directed=False)
            use[mask] |= np.bincount(component)[component] >= 28
    return use


@dataclass
class Proposal:
    step: np.ndarray
    allowed: np.ndarray
    estimates: list
    spread: np.ndarray
    adjacent: np.ndarray


class Weak:
    def __init__(self, references, views, protected, excluded):
        self.refs = references
        self.origin = references[0]
        self.before = references[-1]
        self.blocked = protected | excluded
        self.edges, self.norm = frame(self.origin)
        self.walk, k = transport(self.origin.points, self.norm, self.edges, self.blocked)
        self.parent = dot(self.before.points - self.origin.points, self.norm)
        self.scores = [native(view, self.origin, self.norm, k, self.blocked) for view in views]

    def edit(self, method):
        if method not in ARMS[1:]:
            raise ValueError("Unknown estimator")
        estimates = [estimate(raw, self.walk, method) for raw in self.scores]
        votes = [v.vote for v in estimates]
        agreed = agree(votes)
        spread = uncertainty(estimates)
        adjacent = neighbours(self.edges, votes)
        valid = (agreed.weight > 0) & adjacent & ~self.blocked & (spread <= 0.5)
        allowed = (
            supported_components(self.edges, valid)
            if method == "unsigned"
            else coherent(self.edges, estimates, valid)
        )
        risk = np.minimum(0.5, spread**2)
        u = fit(self.edges, votes, allowed, self.parent, risk, 0.12 if method == "short" else CAP)
        step = preserve(self.refs, self.before, (u - self.parent)[:, None] * self.norm)
        return Proposal(step, allowed, estimates, spread, adjacent)
