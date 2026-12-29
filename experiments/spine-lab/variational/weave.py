"""Reconstruct scalar contrast on a fine reference lattice with explicit slice exposures."""

from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix


@dataclass(frozen=True)
class Result:
    linear: np.ndarray
    fused: np.ndarray
    support: np.ndarray
    affine: np.ndarray
    prediction: np.ndarray


def exposure(count, factor, fraction):
    """Integral of linear basis functions across each observed box slice, in lattice units."""
    centre = (factor * np.arange(count))[:, None]
    depth = (count - 1) * factor + 1
    offset = centre - np.arange(depth)
    half = 0.5 * fraction * factor

    def integral(t):
        x = np.clip(t, -1, 1)
        return np.where(x <= 0, 0.5 * (1 + x) ** 2, 1 - 0.5 * (1 - x) ** 2)

    op = integral(offset + half) - integral(offset - half)
    return (op / op.sum(1, keepdims=True)).astype("f")


def rays(view, affine, shape, chunk=16384):
    """Yield sparse normalized exposure matrices and acquired pixels over complete rays."""
    image = view.image
    a = np.linalg.solve(affine, image.affine)
    through = np.linalg.solve(affine[:3, :3], image.direction[:, 2] * view.thickness)
    steps = max(3, min(10, int(np.ceil(1.5 * np.linalg.norm(through)))))
    samples = (np.arange(steps) + 0.5) / steps - 0.5
    # C order on (depth, width, height) permits sparse multiplication along depth.
    stride = np.array([shape[1], 1, shape[0] * shape[1]])
    corners = np.indices((2, 2, 2)).reshape(3, -1).T
    limit = np.array(shape) - 1
    for first in range(0, image.data.size, chunk):
        end = min(first + chunk, image.data.size)
        coords = np.unravel_index(np.arange(first, end), image.shape)
        centre = np.stack(coords, axis=1) @ a[:3, :3].T + a[:3, 3]
        ok = (np.minimum(centre, limit - centre) >= np.abs(through) * 0.5 - 1.0e-7).all(axis=1)
        if not ok.any():
            continue
        xyz = np.clip(centre[ok, None, :] + samples[None, :, None] * through, 0, limit)
        base = np.minimum(np.floor(xyz).astype(int), limit - 1)
        frac = xyz - base
        cols = (base @ stride)[:, :, None] + corners @ stride
        weights = np.ones(cols.shape, dtype="f")
        for j in range(3):
            w = frac[:, :, j, None]
            weights *= np.where(corners[:, j], w, 1 - w)
        indptr = np.arange(len(cols) + 1) * steps * 8
        op = csr_matrix(
            ((weights / steps).ravel(), cols.ravel(), indptr),
            shape=(len(cols), int(np.prod(shape))),
        )
        op.sum_duplicates()
        op.eliminate_zeros()
        yield op, image.data[coords][ok].astype("f")


def transfer(observed, approx):
    """Estimate one same-polarity affine contrast map per intersecting acquisition."""

    def spread(values):
        lo, mid, hi = np.percentile(values, [5, 50, 95])
        return mid, hi - lo, np.clip(values, lo, hi)

    ob, span, x = spread(observed)
    ref, width, y = spread(approx)
    if min(span, width) < 1.0e-5 or width < 0.035:
        return None
    x = x - x.mean()
    y = y - y.mean()
    correlation = float((x @ y) / np.sqrt((x @ x) * (y @ y)))
    if correlation < 0.38:
        return None
    gain = width / span
    reliability = np.clip((correlation - 0.38) / 0.45, 0, 1)
    return float(gain), float(ref - ob * gain), float(reliability)


def aligned(group, residual, initial, axis, affine):
    """Test for a coherent translation along the intersection of the acquired planes.

    This direction is resolved in-plane by both acquisitions. The one-parameter
    fit is diagnostic only. Refuse the view instead of modifying registration.
    """
    along = np.cross(affine[:3, 2], axis)
    along /= np.linalg.norm(along)
    coord = np.linalg.solve(affine[:3, :3], along)
    gradient = np.zeros_like(initial)
    for i in range(2):
        gradient += float(coord[i]) * np.gradient(initial, axis=i + 1)
    g = np.concatenate([b @ gradient.ravel() for b, _ in group]).astype(float)
    energy = g @ g
    rr = residual @ residual
    if energy < 1.0e-8 or rr < 1.0e-8:
        return True
    product = residual @ g
    return abs(product / energy) < 0.65 or product**2 / (energy * rr) < 0.075


def reconstruct(reference, others, *, factor=3, hidden=(), iterations=12, cross=1.0):
    """Alternate robust back-projection and edge-preserving diffusion.

    Intensities in the reference are on an approximately unit display range.
    Omitted primary planes are excluded also from initialization and contrast fitting.
    """
    image = reference.image
    w, h, d = image.shape
    keep = np.ones(d, bool)
    hide = np.asarray(hidden)
    if (
        not isinstance(factor, int)
        or factor < 2
        or min(w, h, d) < 3
        or iterations < 1
        or cross < 0
        or (hide.size and (hide.dtype.kind not in "iu" or hide.min() <= 0 or hide.max() >= d - 1))
    ):
        raise ValueError("Need bracketing reference planes and a positive refinement factor")
    keep[hide.astype(int)] = False
    kept = np.flatnonzero(keep)
    data = np.ascontiguousarray(image.data[:, :, kept].transpose(2, 0, 1), dtype="f")
    if not np.isfinite(data).all():
        raise ValueError("Invalid acquired intensity")
    a = image.affine.copy()
    a[:3, 2] /= factor
    m = (d - 1) * factor + 1
    z = np.arange(m) / factor
    j = np.clip(np.searchsorted(kept, z), 1, len(kept) - 1)
    t = ((z - kept[j - 1]) / (kept[j] - kept[j - 1])).astype("f")
    initial = (1 - t[:, None, None]) * data[j - 1] + t[:, None, None] * data[j]
    op = exposure(d, factor, reference.thickness / image.spacing[2])
    r = csr_matrix(op[keep])
    blocks = []
    support = np.zeros(initial.size, dtype="f")
    if cross:
        for view in others:
            if abs(view.image.direction[:, 2] @ image.direction[:, 2]) > 0.80:
                continue
            group = list(rays(view, a, (w, h, m)))
            if not group:
                continue
            ys = np.concatenate([y for _, y in group])
            approx = np.concatenate([b @ initial.ravel() for b, _ in group])
            fit = transfer(ys, approx)
            if fit is None:
                continue
            gain, bias, reliable = fit
            if not aligned(
                group, gain * ys + bias - approx, initial, view.image.direction[:, 2], a
            ):
                continue
            for b, y in group:
                weight = cross * reliable
                blocks.append((b, gain * y + bias, weight))
                support += b.T @ np.full(len(y), weight, dtype="f")
    # Majorize each normalized row's squared residual by its convex combination
    # of squared pixel increments. Each pairwise edge has diagonal bound 2w.
    ref_mass = np.asarray(r.sum(axis=0)).ravel()[:, None, None].astype("f")
    x = initial.copy()
    pitches = np.linalg.norm(a[:3, :3], axis=0)[[2, 0, 1]]
    anchor = 0.025
    for _ in range(iterations):
        residual = r @ x.reshape(m, -1) - data.reshape(len(data), -1)
        grad = (r.T @ residual).reshape(x.shape)
        grad += anchor * (x - initial)
        mass = ref_mass + support.reshape(x.shape) + anchor
        for b, y, confidence in blocks:
            err = b @ x.ravel() - y
            grad += (b.T @ (confidence * np.clip(err, -0.105, 0.105))).reshape(x.shape)
        for axis, pitch in enumerate(pitches):
            low = tuple(slice(None, -1) if j == axis else slice(None) for j in range(3))
            high = tuple(slice(1, None) if j == axis else slice(None) for j in range(3))
            change = x[high] - x[low]
            # Charbonnier conductance in physical coordinates.
            penalty = (0.095 if axis == 0 else 0.035) / float(pitch**2)
            weight = penalty / np.sqrt(1 + (change / float(0.065 * pitch)) ** 2)
            flow = weight * change
            grad[low] -= flow
            grad[high] += flow
            mass[low] += 2 * weight
            mass[high] += 2 * weight
        x -= grad / mass
        np.clip(x, -0.08, 1.08, out=x)
    sim = (csr_matrix(op) @ x.reshape(m, -1)).reshape(d, w, h)
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite volume")
    return Result(
        *(np.moveaxis(v, 0, -1) for v in (initial, x, support.reshape(x.shape) > 1.0e-6)),
        a,
        np.moveaxis(sim, 0, -1),
    )
