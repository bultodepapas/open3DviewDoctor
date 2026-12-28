"""Per-acquisition edge observations and the final bounded surface choices."""

import numpy as np
from disc13 import adjacency, guarded, ramp, smooth, unit
from scipy import ndimage
from scipy.spatial import cKDTree

from trasluz.simulate.section import Plane

STEP = 0.4
SIGMA = 0.45
OFFSET = np.arange(-30, 31) * 0.20


def normal(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-10)


def segments(m, norm, pl):
    xyz = pl.to_plane(m.points)
    xyz[:, :2] *= pl.pitch
    xyz[:, 2] += 1.7e-7
    above = xyz[:, 2] > 0
    sel = above[m.triangles]
    ids = np.flatnonzero(sel.any(1) & ~sel.all(1))
    if not len(ids):
        return None
    t = m.triangles[ids]
    labels = sel[ids]
    endpoints = []
    for flag in (True, False):
        ii, jj = np.where((labels == flag) & (np.roll(labels, -1, axis=1) != flag))
        a, b = t[ii, jj], t[ii, (jj + 1) % 3]
        f = xyz[a, 2] / (xyz[a, 2] - xyz[b, 2])
        endpoints.append(xyz[a, :2] + (xyz[b, :2] - xyz[a, :2]) * f[:, None])
    a, b = endpoints
    delta = b - a
    length = np.linalg.norm(delta, axis=1)
    orientation = pl.to_mm[:3, :2] / pl.pitch
    onplane = norm[ids] @ orientation
    valid = length > 1e-8
    return a[valid], delta[valid], length[valid], onplane[valid], norm[ids][valid]


def rays(seg, axis):
    a, d, len_, onplane, n3 = seg
    count = np.ceil(len_ / STEP).astype(int)
    idx = np.repeat(np.arange(len(a)), count)
    f = (np.arange(len(idx)) + 0.5 - (np.cumsum(count) - count)[idx]) / count[idx]
    uv = a[idx] + d[idx] * f[:, None]
    lens = len_[idx] / count[idx]
    zone = n3 @ axis
    return uv, normal(onplane[idx]), lens, np.linalg.norm(onplane[idx], axis=1), zone[idx], n3[idx]


def profile(image, pitch):
    grad = np.stack(
        [
            ndimage.gaussian_filter(image.astype("f"), sigma=SIGMA / pitch, order=order) / pitch[i]
            for i, order in enumerate([(1, 0), (0, 1)])
        ]
    )
    magnitude = np.hypot(*grad)
    # Exclude padded zeros before choosing a common per-slice gradient threshold.
    pixels = magnitude[image != 0]
    if not len(pixels):
        raise ValueError("Blank slice")
    p75, p99 = np.percentile(pixels, [75, 99])
    return grad, max(p75, 0.15 * p99)


def peakdist(field, floor, p, t, pitch):
    uv = (p[:, None, :] + OFFSET[None, :, None] * t[:, None, :]) / pitch
    response = np.abs(
        sum(
            ndimage.map_coordinates(g, uv.transpose(2, 0, 1), order=1) * t[:, j, None]
            for j, g in enumerate(field)
        )
    )
    left, middle, right = response[:, :-2], response[:, 1:-1], response[:, 2:]
    curve = 2 * middle - left - right
    good = (middle >= left) & (middle > right) & (middle > floor) & (curve > 1e-8)
    f = np.divide(0.5 * (right - left), curve, out=np.zeros_like(curve), where=good)
    pos = OFFSET[None, 1:-1] + np.clip(f, -0.5, 0.5) * 0.2
    return np.where(good, pos, np.inf)


def acquire(mesh, delta, image, thickness):
    """Accumulate a soft advantage over no motion at native triangle crossings."""
    trial = np.arange(5) / 4
    axis = np.linalg.eigh(np.cov(mesh.points.T))[1][:, 0]
    tree = cKDTree(mesh.points)
    norm = unit(mesh.area_vectors())
    rows = np.zeros((len(delta), 6))
    for j in range(image.shape[2]):
        mat = image.affine.copy()
        mat[:3, 3] += j * mat[:3, 2]
        pl = Plane(image.data[:, :, j], mat, thickness)
        seg = segments(mesh, norm, pl)
        if seg is None:
            continue
        p, t, w, sin, _, n = rays(seg, axis)
        ok = sin > 0.72
        if not ok.any():
            continue
        p, t, w, sin, n = [x[ok] for x in (p, t, w, sin, n)]
        world = (p / pl.pitch) @ mat[:3, :2].T + mat[:3, 3]
        dist, ix = tree.query(world, k=3)
        weights = 1 / (0.10 + dist**2)
        weights /= weights.sum(1, keepdims=True)
        step = (np.sum(weights[:, :, None] * delta[ix], axis=1) * n).sum(1) / sin
        peaks = peakdist(*profile(pl.image, pl.pitch), p, t, pl.pitch)
        err = np.min(abs(peaks[:, :, None] - step[:, None, None] * trial), axis=1)
        quality = np.exp(-0.5 * (err / 0.48) ** 2)
        advantage = quality - quality[:, :1]
        np.add.at(
            rows,
            ix.ravel(),
            (
                weights[:, :, None]
                * w[:, None, None]
                * np.column_stack((advantage, np.ones(len(w))))[:, None, :]
            ).reshape(-1, len(trial) + 1),
        )
    return rows


def supported(mesh, delta, records, barriers):
    """The first record is the primary contrast. Other orientations can veto a shift."""
    graph = adjacency(mesh)
    rr = np.array([smooth(graph, m, 7) for m in records])
    mass = rr[:, :, -1:]
    votes = rr[:, :, :-1] / (0.02 + mass)
    weights = mass / (mass + 0.055)
    wts = weights.copy()
    wts[0] *= 2.0
    veto = np.max(np.maximum(0, -votes) * weights, axis=0)
    fractions = np.arange(5) / 4
    quality = (votes * wts).sum(0) / (0.25 + wts.sum(0)) - 0.38 * veto - 0.025 * fractions
    factor = fractions[quality.argmax(1)] * ramp(quality.max(1), 0.01, 0.065)
    local = smooth(graph, factor, 8)
    local *= ramp(local, 0.055, 0.34)
    return guarded(mesh, smooth(graph, local[:, None] * delta, 4), barriers)


def illustrated(mesh, axis, delta, amount, barriers):
    """Separate illustration of the potential attachment. Keep it out of tissue measurements."""
    graph = adjacency(mesh)
    z = np.linalg.eigh(np.cov(mesh.points.T))[1][:, 0]
    if z[2] < 0:
        z = -z
    dot = unit(smooth(graph, mesh.point_normals(), 4)) @ z
    raw = axis @ z
    mu = smooth(graph, raw, 12)
    weight = smooth(graph, (np.abs(raw) > 0.05).astype(float), 12)
    height = (
        np.sign(dot)
        * np.minimum(2.45, np.abs(mu) / (0.07 + weight) * 1.19)
        * ramp(weight, 0.05, 0.57)
        * ramp(abs(dot), 0.10, 0.65)
    )
    motion = z * smooth(graph, height, 3)[:, None] + (delta - z * (delta @ z)[:, None]) * (
        0.45 + 0.55 * amount[:, None]
    )
    return guarded(mesh, motion, barriers)


def options(mesh, axis, regular, acquisitions, barriers):
    """Propose two shapes on one index set. Select the review surface only after a second read."""
    delta = regular.points - mesh.points
    records = [acquire(mesh, delta, v, t) for v, t in acquisitions]
    if not records or not np.any(records[0][:, -1]):
        raise ValueError("No primary plane intersects the disc")
    records = [r for r in records if np.any(r[:, -1])]
    graph = adjacency(mesh)
    rr = np.array([smooth(graph, r, 7) for r in records])
    mass = rr[:, :, -1:]
    votes = rr[:, :, :-1] / (0.02 + mass)
    weights = mass / (mass + 0.055)
    fractions = np.arange(5) / 4
    score = (votes * weights).sum(0) / (weights.sum(0) + 0.25) - 0.014 * fractions
    best = score.argmax(1)
    count = ((votes > 0.05) & (weights > 0.15)).sum(0)
    peaks = count[np.arange(len(delta)), best]
    gate = ramp(score.max(1), 0.016, 0.125) * np.where(peaks > 1, 1.0, 0.6)
    amount = smooth(graph, fractions[best] * gate, 6) * ramp(smooth(graph, gate, 4), 0.04, 0.34)
    return supported(mesh, delta, records, barriers), illustrated(
        mesh, axis, delta, amount, barriers
    )
