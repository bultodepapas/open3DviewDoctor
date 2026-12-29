"""Find persistent, ordered intensity transitions using long native-plane transects."""

from dataclasses import dataclass
from functools import lru_cache

import elastic
import numpy as np
from conditional import dot, fit, preserve, strength, supported_components, tail_probability
from scipy.ndimage import map_coordinates
from scipy.sparse.csgraph import connected_components
from scipy.special import ndtr
from stress_gray import neighbours

S = np.linspace(-4.5, 4.5, 31)
LOC = np.linspace(-3.4, 3.4, 35)
LEFT, RIGHT = np.triu_indices(len(LOC), k=5)
BASIS = np.stack([np.ones_like(S) / np.sqrt(len(S)), S / np.linalg.norm(S)])
REMOVE = np.eye(len(S)) - BASIS.T @ BASIS
CAP = 0.22
ARMS = ("rank", "local", "full", "pair", "extend", "revisit")


@dataclass
class Peaks:
    left: np.ndarray
    right: np.ndarray
    weight: np.ndarray
    pair: np.ndarray
    sampled: np.ndarray

    @classmethod
    def zeros(cls, n):
        return cls(np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n, bool), np.zeros(n, bool))


@lru_cache(maxsize=48)
def dictionary(width):
    """Eliminate the intercept and the linear drift for each possible step."""
    raw = ndtr((S[None] - LOC[:, None]) / width) @ REMOVE
    norm = np.linalg.norm(raw, axis=1)
    unit = raw / np.maximum(1.0e-12, norm[:, None])
    rho = np.sum(unit[LEFT] * unit[RIGHT], axis=1)
    return unit, rho, np.maximum(1 - rho * rho, 1e-12)


def likelihood(explained, energy):
    # Effective contrast evidence after projecting the amplitudes out.
    return np.maximum(1 - explained / energy[:, None], 0.005) ** -8


def profiles(curves, widths, noise):
    """Variable projection with separate location moments for each ordered branch."""
    peaks = Peaks.zeros(len(curves))
    if not len(curves):
        return peaks
    pooled = np.median(curves, axis=1)
    y = pooled @ REMOVE
    scatter = np.median(np.abs(curves - pooled[:, None, :]), axis=(1, 2))
    std = np.maximum(np.maximum(scatter, noise), 1e-8) * 0.67
    total = np.einsum("ij,ij->i", y, y) + 20 * std**2
    bins = np.maximum(3, np.rint(widths * 10).astype(int))
    good = np.ptp(pooled, axis=1) > 3.5 * noise
    for b in np.unique(bins[good]):
        selected = np.flatnonzero(good & (bins == b))
        unit, rho, det = dictionary(b / 10)
        for start in range(0, len(selected), 384):
            ids = selected[start : start + 384]
            corr = y[ids] @ unit.T
            one = likelihood(corr**2, total[ids])
            a = corr[:, LEFT]
            bproj = corr[:, RIGHT] - a * rho
            pair = likelihood(a * a + bproj * bproj / det, total[ids])
            # Compare integrated likelihoods, penalizing the additional jump.
            e1 = one.mean(1) / 10
            e2 = pair.mean(1) / 100
            two = e2 > 3 * e1
            certain = two | (e1 > 0.70 * e2)
            support = np.maximum(e1, e2)
            one /= one.sum(1, keepdims=True)
            pair /= pair.sum(1, keepdims=True)
            mu = one @ LOC
            low = pair @ LOC[LEFT]
            high = pair @ LOC[RIGHT]
            sd2 = np.where(
                two,
                np.maximum(pair @ LOC[LEFT] ** 2 - low**2, pair @ LOC[RIGHT] ** 2 - high**2),
                one @ LOC**2 - mu**2,
            )
            valid = certain & (support > 6) & (sd2 < 0.36**2)
            peaks.left[ids] = np.where(two, low, mu)
            peaks.right[ids] = np.where(two, high, mu)
            peaks.weight[ids] = np.where(
                valid, support / (1 + support) / (1 + np.maximum(sd2, 0) / 0.45**2), 0
            )
            peaks.pair[ids] = two & valid
    return peaks


def read(view, points, normals, blocked):
    """Project the longer sampling interval onto one physical slice at a time."""
    im = view.image
    peaks = Peaks.zeros(len(points))
    if view.scale <= 0:
        return peaks
    q = im.patient_to_index(points)
    n = normals @ im.direction
    p = np.linalg.norm(n[:, :2], axis=1)
    k = np.rint(q[:, 2])
    dz = (k - q[:, 2]) * im.spacing[2]
    use = np.flatnonzero(
        ~blocked & (p >= 0.68) & (np.abs(dz) <= view.thickness / 2) & (k >= 0) & (k < im.shape[2])
    )
    psf = np.array([0.70 * im.spacing[0], 0.70 * im.spacing[1], view.thickness / 2.355])
    for start in range(0, len(use), 2048):
        ids = use[start : start + 2048]
        axis = n[ids, :2] / p[ids, None]
        along = (S - dz[ids, None] * n[ids, 2, None]) / p[ids, None]
        samples = along[:, :, None] * axis[:, None, :]
        across = axis[:, ::-1] * [-1, 1]
        bundle = across[:, None, :] * np.array([-0.65, 0, 0.65])[:, None]
        xy = q[ids, None, None, :2] + (samples[:, None] + bundle[:, :, None]) / im.spacing[:2]
        ok = ((xy >= 0) & (xy <= np.array(im.shape[:2]) - 1)).all(axis=(1, 2, 3))
        if not ok.any():
            continue
        ids = ids[ok]
        x, y = np.moveaxis(xy[ok], -1, 0)
        coords = np.stack((x, y, np.broadcast_to(k[ids, None, None], x.shape)))
        curves = map_coordinates(im.data, coords, order=1, prefilter=False, output=float)
        fit = profiles(curves, np.linalg.norm(n[ids] * psf, axis=1), view.noise)
        peaks.left[ids] = fit.left
        peaks.right[ids] = fit.right
        peaks.pair[ids] = fit.pair
        peaks.sampled[ids] = True
        peaks.weight[ids] = fit.weight * p[ids] ** 2 * (1 - 0.6 * (dz[ids] / view.thickness) ** 2)
    return peaks


def assign(peaks, edges=None):
    """Transport branch identity only through a coherent double-transition patch."""
    gap = np.clip((np.abs(peaks.right) - np.abs(peaks.left)) / 0.8, -1, 1)
    choice = gap.copy()
    if edges is not None and peaks.pair.any():
        ids = np.flatnonzero(peaks.pair)
        shared = edges[ids][:, ids].tocoo()
        i, j = ids[shared.row], ids[shared.col]
        continuous = (np.abs(peaks.left[i] - peaks.left[j]) <= 0.65) & (
            np.abs(peaks.right[i] - peaks.right[j]) <= 0.65
        )
        shared.data[~continuous] = 0
        shared.eliminate_zeros()
        _, labels = connected_components(shared, directed=False)
        weight = peaks.weight[ids]
        pooled = np.bincount(labels, weight * gap[ids]) / np.maximum(
            1e-12, np.bincount(labels, weight)
        )
        choice[ids] = np.where(np.bincount(labels)[labels] >= 6, pooled[labels], gap[ids])
    shift = np.where(choice >= 0, peaks.left, peaks.right)
    valid = (np.abs(shift) < 1.65) & (~peaks.pair | (np.abs(choice) > 0.25)) & (peaks.weight > 0)
    return elastic.Evidence(np.where(valid, shift, 0), np.where(valid, peaks.weight, 0))


def controls(origin, normal, views):
    idx = np.linspace(0, len(normal) - 1, min(len(normal), 384), dtype=int)
    points = np.concatenate([origin.points[idx] + t * normal[idx] for t in (-7.5, 7.5)])
    n = np.tile(normal[idx], (2, 1))
    none = np.zeros(len(n), bool)
    fits = [read(v, points, n, none) for v in views]
    covered = np.stack([f.sampled for f in fits]).sum(axis=0) >= 2
    return strength([assign(f) for f in fits])[covered]


def candidates(method, votes, dual, old, parent):
    """The new hypotheses must have direct support on at least two series."""
    ref = elastic.agree(votes)
    double = np.sum(dual & (np.stack([v.weight for v in votes]) > 0), axis=0) >= 2
    if method == "pair":
        return double & ~old
    new = ~old & (double | (ref.weight > 1.1))
    if method == "full":
        return new | old
    if method == "revisit":
        return new | (double & (np.abs(ref.shift - parent) > 0.60))
    if method in ("local", "extend"):
        return new
    raise ValueError("Unknown branch policy")


@dataclass
class Edit:
    step: np.ndarray
    permitted: np.ndarray
    votes: list
    rank: np.ndarray
    adjacent: np.ndarray
    dual: np.ndarray


class Pass:
    def __init__(self, references, views, protected, old):
        self.references = references
        self.origin, self.before = references[0], references[-1]
        self.protected, self.old = protected, old
        self.edges, self.norm = elastic.frame(self.origin)
        self.parent = dot(self.before.points - self.origin.points, self.norm)
        self.peaks = [read(v, self.origin.points, self.norm, protected) for v in views]
        self.controls = controls(self.origin, self.norm, views)
        self.dual = np.stack([p.pair for p in self.peaks])

    def edit(self, method):
        if method not in ARMS[1:]:
            raise ValueError("Unexpected arm")
        votes = [assign(p, None if method == "local" else self.edges) for p in self.peaks]
        ref = elastic.agree(votes)
        rank = tail_probability(self.controls, strength(votes))
        nearby = neighbours(self.edges, votes)
        sufficient = candidates(method, votes, self.dual, self.old, self.parent)
        # A stable neighbour may substantiate a patch without needing another edit.
        mask = (ref.weight > 0) & nearby & ~self.protected & (rank <= 0.12)
        permitted = supported_components(self.edges, mask) & sufficient
        target = fit(self.edges, votes, permitted, self.parent, rank, CAP)
        step = (target - self.parent)[:, None] * self.norm
        step = preserve(self.references, self.before, step)
        return Edit(step, permitted, votes, rank, nearby, self.dual)
