"""Transport native observations from bracketing and intersecting planes into one tangent chart."""

import cross_gp
import margin_reader
import margins
import numpy as np
import profile_fit
from conditional import dot

OFFSETS = (-1, 0, 1)


def chart(normals):
    axis = np.eye(3)[np.abs(normals).argmin(1)]
    u = np.cross(normals, axis)
    u /= np.linalg.norm(u, axis=1)[:, None]
    return u, np.cross(normals, u)


def observe(views, points, normals, curvature, *, hide_primary=False):
    """Output per-view triples of (u,v,residual shift,SD,contrast sign), SD=0 if absent."""
    size = len(points)
    if not np.allclose(dot(normals, normals), 1.0, atol=1.0e-5) or curvature.shape != (size,):
        raise ValueError("Need unit normals and one curvature per site")
    out = np.zeros((size, len(views), 3, 5))
    if not size:
        return out
    u, v = chart(normals)
    for a, view in enumerate(views):
        im = view.image
        axis = im.direction[:, 2]
        depth = im.patient_to_index(points)[:, 2]
        product = normals @ axis
        p2 = 1 - product**2
        for slot, offset in enumerate(OFFSETS):
            if hide_primary and a == 0 and offset == 0:
                continue
            k = np.rint(depth) + offset
            dz = (k - depth) * im.spacing[2]
            # Smallest tangent translation reaching this slice centre.
            tangent = (axis - product[:, None] * normals) * (dz / np.maximum(p2, 1.0e-8))[:, None]
            radius2 = dot(tangent, tangent)
            usable = (p2 >= 0.70**2) & (radius2 <= 6.5**2) & (k >= 0) & (k < im.shape[2])
            sag = 0.5 * curvature * radius2
            usable &= np.abs(sag) < 1.25
            if not usable.any():
                continue
            ix = np.flatnonzero(usable)
            q = points[ix] + tangent[ix]
            n = normals[ix]
            curve = curvature[ix]
            raw = margin_reader.read(view, q, n, curve, np.zeros(len(ix), bool))
            # Require both slice sensitivity profiles to support a shared transition.
            good = margins.evidence(np.stack((raw, raw)), "shrink")[1][0]
            fit = profile_fit.refine(view, q, n, curve, raw, good)
            loc = raw[:, :, 0].mean(1)
            z, d, sd, _, scale, amp, rms, drift = fit.T
            good &= (z < 3.5) & (scale > 0) & (raw[:, 0, 1] * amp > 0) & (np.abs(d - loc) < 0.36)
            good &= (sd <= 0.34) & (np.abs(amp) >= 1.8) & (rms < 2.8) & (drift <= 0.6)
            shift = 0.30 * loc + 0.70 * d + sag[ix]
            good &= np.abs(shift) < 1.55
            variance = np.maximum(raw[:, :, 4].max(1), sd) ** 2 + 0.21 * (loc - d) ** 2 + 0.035**2
            # Distant observations incur extra uncertainty from curvature transport.
            variance += (0.018 * radius2[ix]) ** 2 + (0.24 * sag[ix]) ** 2
            sample = np.stack(
                (
                    dot(tangent[ix], u[ix]),
                    dot(tangent[ix], v[ix]),
                    shift,
                    np.sqrt(variance),
                    np.sign(amp),
                ),
                axis=-1,
            )
            out[ix[good], a, slot] = sample[good]
    if not np.isfinite(out).all():
        raise ValueError("Nonfinite cross-section fit")
    return out


def predict(samples, *, length=4.0, registration=0.10):
    """Only distinct acquisitions count as separate groups in the covariance model."""
    if samples.ndim != 4 or samples.shape[2:] != (3, 5) or not np.isfinite(samples).all():
        raise ValueError("Invalid chart")
    n, k = samples.shape[:2]
    values = samples.reshape(n, k * 3, 5)
    return cross_gp.predict(
        values[:, :, :2],
        values[:, :, 2],
        values[:, :, 3],
        np.repeat(np.arange(k), 3),
        length=length,
        registration=registration,
    )


def screen(samples):
    """Exclude a stack with a coherent signed mismatch against primary brackets.

    Operates only on observed neighbours. A missing central plane is never
    needed to screen its intersecting views. No registration is changed.
    """
    out = samples.copy()
    first = samples[:, 0, ::2]
    ok = (first[:, :, 3] > 0).all(1) & (first[:, 0, 4] == first[:, 1, 4])
    level = first[:, :, 2].mean(1)
    for j in range(1, samples.shape[1]):
        valid = ok & (samples[:, j, 1, 3] > 0)
        residual = samples[valid, j, 1, 2] - level[valid]
        if (
            len(residual) >= 20
            and abs(np.median(residual)) > 0.22
            and abs(np.sign(residual).mean()) > 0.66
        ):
            out[:, j] = 0
    return out
