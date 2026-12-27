"""Candidate ways to move an outline to where the image puts it. One structure against the rest.

Every candidate takes (image, inside field with 0 at the outline, positive inside) and returns
such a field on the same grid. ``REFINERS[name](image, labels, field, ours)``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage


@dataclass(frozen=True)
class Band:
    reach: float = 1.5  # mm the outline may move
    core: float = 0.75  # mm away from the outline where statistics are taken
    far: float = 5.0  # outside statistics come from this close
    rho: float = 5.0  # mm, width of the neighbourhood for statistics
    data: float = 1.0
    prior: float = 1.0
    smooth: float = 1.0
    edge: float = 1.0  # contrast (in noise units) that halves the smoothing
    clip: float = 3.0
    steps: int = 40
    temperature: float = 1.0
    balance: int = 0
    gain: float = 4.0


def distance_mm(field: np.ndarray, spacing) -> np.ndarray:
    """Signed distance in the slices, positive inside."""
    inside, out = field > 0, np.zeros(field.shape, np.float32)
    half = min(spacing[:2]) / 2
    for k in range(field.shape[2]):
        m = inside[:, :, k]
        if not m.any():
            out[:, :, k] = -99
            continue
        out[:, :, k] = np.where(
            m,
            ndimage.distance_transform_edt(m, sampling=spacing[:2]) - half,
            half - ndimage.distance_transform_edt(~m, sampling=spacing[:2]),
        )
    return out


def local_model(image, where, sigma):
    """Local mean and spread of the image over ``where``."""
    w = ndimage.gaussian_filter(where.astype(np.float32), sigma) + 1e-6
    mean = ndimage.gaussian_filter(np.where(where, image, 0).astype(np.float32), sigma) / w
    square = ndimage.gaussian_filter(np.where(where, image**2, 0).astype(np.float32), sigma) / w
    return mean, np.sqrt(np.maximum(square - mean**2, 1e-6)), w


def region(image, labels, field, ours, p: Band = Band()):
    """Inside and outside described by their local mean and spread (mean-field on a grid graph)."""
    box = _box(field > 0, labels.spacing, p.reach + p.far + 2)
    spacing = np.array(labels.spacing)
    img = image.data[box].astype(np.float32)
    d = distance_mm(field[box], spacing)
    scale = np.percentile(img, 99) + 1e-6
    img = img / scale
    sigma = [p.rho / s for s in spacing]
    mean_in, sd_in, _ = local_model(img, d > p.core, sigma)
    mean_out, sd_out, _ = local_model(img, (d < -p.core) & (d > -p.far), sigma)
    floor = 0.02
    sd_in, sd_out = np.maximum(sd_in, floor), np.maximum(sd_out, floor)
    ratio = (
        ((img - mean_out) / sd_out) ** 2 / 2
        + np.log(sd_out)
        - ((img - mean_in) / sd_in) ** 2 / 2
        - np.log(sd_in)
    )
    unary = p.data * np.clip(ratio, -p.clip, p.clip) + p.prior * d / p.reach
    noise = np.minimum(sd_in, sd_out)
    if not p.balance:
        return _settle(field, box, img, noise, d, unary, spacing, p)
    # The model's outline is right on average: no net movement over a neighbourhood.
    push = np.zeros_like(d)
    start = np.clip(d / spacing[:2].min() + 0.5, 0, 1)
    wall = ndimage.gaussian_filter((np.abs(d) < 0.75).astype(np.float32), sigma) / 1.5 + 1e-4
    for _ in range(p.balance):
        out = _settle(field, box, img, noise, d, unary + push, spacing, p)
        moved = ndimage.gaussian_filter((out[box] + 1) / 2 - start, sigma) / wall
        push -= p.gain * moved
    return out


def edge(image, labels, field, ours, p: Band = Band(data=0.0, smooth=3.0)):
    """No statistics: the outline settles in the strongest edge near by."""
    return region(image, labels, field, ours, p)


def flux(image, labels, field, ours, p: Band = Band(), blur=0.7, gain=2.0, fade=1.0):
    """The outline settles where the image is steepest across it (zero of the Laplacian), counted
    with the sign the edge has in the neighbourhood: bright to dark or dark to bright."""
    box = _box(field > 0, labels.spacing, p.reach + 4)
    spacing = np.array(labels.spacing)
    img = image.data[box].astype(np.float32)
    d = distance_mm(field[box], spacing)
    flat = spacing < 1.5
    pixel = spacing[flat].min()
    sigma = np.where(flat, blur * pixel / spacing, 0.0)
    soft = ndimage.gaussian_filter(img, sigma)
    d_soft = ndimage.gaussian_filter(np.clip(d, -4, 4), np.where(flat, 0.75 / spacing, 0.0))
    slope = lap = size = 0.0
    for axis in np.flatnonzero(flat):
        a, b = np.gradient(soft, spacing[axis], axis=axis), np.gradient(d_soft, spacing[axis], axis=axis)
        slope, size = slope - a * b, size + b * b
        lap = lap + np.gradient(a, spacing[axis], axis=axis)
    slope = slope / np.sqrt(size + 1e-6)  # per mm, going outwards
    around = [p.rho / s for s in spacing]
    near = np.exp(-((d / 0.75) ** 2) / 2) * (np.abs(d) < p.reach)
    weight = ndimage.gaussian_filter(near, around) + 1e-6
    mean = ndimage.gaussian_filter(near * slope, around) / weight
    power = np.sqrt(ndimage.gaussian_filter(near * slope**2, around) / weight) + 1e-6
    # +1 or -1 where the edge has one direction all around, near 0 where it has none.
    side = np.clip(fade * mean / power * 2, -1, 1)
    unary = gain * np.tanh(side * lap * pixel / power) + p.prior * d / p.reach
    noise = np.maximum(power * pixel, 1e-6)
    return _settle(field, box, img, noise, d, unary, spacing, p)


def _settle(field, box, img, noise, d, unary, spacing, p: Band):
    free = np.abs(d) < p.reach
    u = np.where(d > 0, 1.0, -1.0).astype(np.float32)
    links = []
    for axis in range(3):
        step = np.diff(img, axis=axis)
        n = np.take(noise, range(noise.shape[axis] - 1), axis=axis)
        reach = (spacing.min() / spacing[axis]) ** 2
        links.append(p.smooth * reach / (1 + (step / (p.edge * n)) ** 2))
    u = np.where(free, np.tanh(unary / (2 * p.temperature)), u).astype(np.float32)
    for _ in range(p.steps):
        pull = np.zeros_like(u)
        for axis, w in enumerate(links):
            lo = [slice(None)] * 3
            hi = [slice(None)] * 3
            lo[axis], hi[axis] = slice(None, -1), slice(1, None)
            pull[tuple(lo)] += w * u[tuple(hi)]
            pull[tuple(hi)] += w * u[tuple(lo)]
        new = np.tanh((unary + pull) / (2 * p.temperature))
        u = np.where(free, 0.5 * u + 0.5 * new, u)
    out = np.where(field > 0, 1.0, -1.0).astype(np.float32)
    out[box] = u
    return out


def _box(mask, spacing, margin):
    where = [np.flatnonzero(mask.any(axis=tuple(a for a in range(3) if a != ax))) for ax in range(3)]
    return tuple(
        slice(max(int(w[0] - margin / s), 0), int(w[-1] + margin / s) + 2)
        for w, s in zip(where, spacing, strict=True)
    )


def smoothed(mm):
    def f(image, labels, field, ours):
        return ndimage.gaussian_filter(field, [mm / s if s < 1.5 else 0 for s in labels.spacing])

    return f


REFINERS = {
    "region": region,
    "edge": edge,
    "bal": lambda *a: region(*a, p=Band(balance=6)),
    "bal-s3": lambda *a: region(*a, p=Band(balance=6, smooth=3.0)),
    "bal-s6": lambda *a: region(*a, p=Band(balance=6, smooth=6.0)),
    "bal-d.3s3": lambda *a: region(*a, p=Band(balance=6, data=0.3, smooth=3.0)),
    "bal-c1": lambda *a: region(*a, p=Band(balance=6, clip=1.0, prior=0.5)),
    "bal-p.3": lambda *a: region(*a, p=Band(balance=6, prior=0.3)),
    "bal-p3": lambda *a: region(*a, p=Band(balance=6, prior=3)),
    "bal-r1": lambda *a: region(*a, p=Band(balance=6, reach=1.0)),
    "bal-rho3": lambda *a: region(*a, p=Band(balance=6, rho=3.0)),
    "bal-rho8": lambda *a: region(*a, p=Band(balance=6, rho=8.0)),
    "flux": flux,
    "flux-s0.3": lambda *a: flux(*a, p=Band(smooth=0.3)),
    "flux-s2": lambda *a: flux(*a, p=Band(smooth=2.0)),
    "flux-p.5": lambda *a: flux(*a, p=Band(prior=0.5)),
    "flux-p2": lambda *a: flux(*a, p=Band(prior=2.0)),
    "flux-g4": lambda *a: flux(*a, gain=4.0),
    "flux-b1": lambda *a: flux(*a, blur=1.0),
    "flux-b1.5": lambda *a: flux(*a, blur=1.5),
    "flux-r1": lambda *a: flux(*a, p=Band(reach=1.0)),
    "flux-r2": lambda *a: flux(*a, p=Band(reach=2.0)),
    "region-p3": lambda *a: region(*a, p=Band(prior=3.0)),
    "region-d3": lambda *a: region(*a, p=Band(data=3.0)),
    "region-s3": lambda *a: region(*a, p=Band(smooth=3.0)),
    "region-d.3s3": lambda *a: region(*a, p=Band(data=0.3, smooth=3.0)),
    "region-r1": lambda *a: region(*a, p=Band(reach=1.0)),
    "region-r2.5": lambda *a: region(*a, p=Band(reach=2.5)),
}


def stage(**settings):
    """The pipeline's own refinement (trasluz.prepare.refine)."""
    from trasluz.prepare.refine import RefineParameters, outline_field

    def f(image, labels, field, ours):
        inside = np.isin(labels.data, ours)
        out = np.where(inside, 1.0, -1.0).astype(np.float32)
        box = _box(inside, labels.spacing, 5.0)
        p = RefineParameters(**settings)
        got = outline_field(image.data[box], inside[box], np.array(labels.spacing), 1.5, p)
        out[box] = np.clip(got.distance, -2, 2)
        return out

    return f


REFINERS |= {
    "stage": stage(),
    "none": stage(gain=0.0),
    "g1": stage(gain=1.0),
    "g2": stage(gain=2.0),
    "g8": stage(gain=8.0),
    "t.5": stage(together=0.5),
    "t8": stage(together=8.0),
    "n2": stage(neighbours=2.0),
    "n.5": stage(neighbours=0.5),
    "b1": stage(blur_pixels=1.0),
    "b1.5": stage(blur_pixels=1.5),
    "p.5": stage(prior=0.5),
    "p6": stage(prior=6.0),
    "r.7": stage(reach_voxels=0.7),
    "r1.5": stage(reach_voxels=1.5),
    "a3": stage(around=3.0),
    "a10": stage(around=10.0),
    "bal": stage(balance=1.0),
    "u.6": stage(unstair=0.6),
    "bal.5": stage(balance=0.5),
    "bal-g2": stage(balance=1.0, gain=2.0),
    "bal-g8": stage(balance=1.0, gain=8.0),
    "bal-p.5": stage(balance=1.0, prior=0.5),
    "bal-p6": stage(balance=1.0, prior=6.0),
    "bal-a3": stage(balance=1.0, around=3.0),
    "bal-a10": stage(balance=1.0, around=10.0),
    "bal-n2": stage(balance=1.0, neighbours=2.0),
    "bal-t.5": stage(balance=1.0, together=0.5),
    "bal-t8": stage(balance=1.0, together=8.0),
    "bal-b1": stage(balance=1.0, blur_pixels=1.0),
}
