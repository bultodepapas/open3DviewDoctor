"""Three short, deterministic regularized solves on the shared latent lattice.

D uses physical pitches in units of their median. No differences cross the
boundary. F combines the shared acquisition loss with a quadratic penalty
sum(anchor * (u - pilot)²)/2. The latter uses an exact proximal step together
with range projection. Fixed iteration budgets do not imply convergence.
"""

import numpy as np
from scipy.ndimage import gaussian_filter

_AXES = range(3)
_PAIRS = [(i, j) for i in _AXES for j in range(i + 1, 3)]
_EDGES = [
    ((slice(None),) * i + (slice(None, -1),), (slice(None),) * i + (slice(1, None),)) for i in _AXES
]
_ROOT_HALF = 2**-0.5


def _scale(p):
    return np.asarray(np.median(p.spacing) / np.asarray(p.spacing), dtype="f")


def _difference(u, i, scale):
    lo, hi = _EDGES[i]
    out = np.zeros_like(u)
    out[lo] = (u[hi] - u[lo]) * scale[i]
    return out


def _add_adjoint(out, y, i, scale):
    lo, hi = _EDGES[i]
    flux = y[lo] * scale[i]
    out[lo] -= flux
    out[hi] += flux


def _grad(u, scale):
    return np.stack([_difference(u, i, scale) for i in _AXES])


def _adjoint(y, scale):
    out = np.zeros_like(y[0])
    for i in _AXES:
        _add_adjoint(out, y[i], i, scale)
    return out


def _strain(w, scale):
    """Pack sym(Dw) into six components, scaling shear by sqrt(2) for Frobenius norm."""
    out = [_difference(w[i], i, scale) for i in _AXES]
    for i, j in _PAIRS:
        out.append(_ROOT_HALF * (_difference(w[i], j, scale) + _difference(w[j], i, scale)))
    return np.stack(out)


def _strain_adjoint(q, scale):
    out = np.zeros_like(q[:3])
    for i in _AXES:
        _add_adjoint(out[i], q[i], i, scale)
    for k, (i, j) in enumerate(_PAIRS, 3):
        shear = _ROOT_HALF * q[k]
        _add_adjoint(out[i], shear, j, scale)
        _add_adjoint(out[j], shear, i, scale)
    return out


def _project(y, radius):
    norm = np.sqrt(np.einsum("i...,i...->...", y, y))
    y *= radius / np.maximum(norm, radius)


def _anchor(p, scale):
    """Penalize departure from the pilot most where there is little local contrast."""
    g = _grad(p.pilot, scale)
    energy = gaussian_filter(np.einsum("i...,i...->...", g, g), scale)
    return 10 * float(p.bound) / (1 + (energy / max(0.12, 2 * float(p.sigma)) ** 2) ** 2)


def _step(p, u, penalty, step, anchor):
    delta = u - p.pilot - step * (p.gradient(u) + penalty)
    return np.clip(p.pilot + delta / (1 + step * anchor), -0.08, 1.08)


def tgv(p):
    """F(u) + a sum(|Du-w| + 2 |sym Dw|_F), after Knoll et al. (2011)."""
    scale = _scale(p)
    bound = float(p.bound)
    anchor = _anchor(p, scale)
    radius = bound * max(0.002, 0.18 * float(p.sigma))
    # K(u,w) = (Du-w, sym Dw). ||K|| <= ||D||+1 by the triangle inequality.
    # Condat primal-dual steps satisfy 1/tau - dual * ||K||² > bound/2.
    tau = 0.9 / bound
    dual = 0.55 * bound / (2 * float(np.linalg.norm(scale)) + 1) ** 2
    u = p.pilot
    w = np.zeros((3, *u.shape), dtype=u.dtype)
    y = np.zeros_like(w)
    q = np.zeros((6, *u.shape), dtype=u.dtype)
    for _ in range(16):
        new_u = _step(p, u, _adjoint(y, scale), tau, anchor)
        new_w = w + tau * (y - _strain_adjoint(q, scale))
        w_bar = 2 * new_w - w
        y += dual * (_grad(2 * new_u - u, scale) - w_bar)
        q += dual * _strain(w_bar, scale)
        _project(y, radius)
        _project(q, 2 * radius)
        u, w = new_u, new_w
    return u


def phase(p):
    """Ambrosio–Tortorelli variant alternating a phase sweep and an image step.

    Add λ/2 sum[(v²+η)|Du|² + κ²((1-v)² + ρ²|Dv|²)] to F(u).
    A discontinuity can lower v and reduce smoothing across the jump.
    """
    scale = _scale(p)
    bound = float(p.bound)
    anchor = _anchor(p, scale)
    strength = bound * 0.5
    degree = 2 * float(scale @ scale)
    k2 = max(0.08, 1.5 * float(p.sigma)) ** 2
    rho2 = 0.55**2
    eta = 0.005
    step = 1 / (bound + 2 * degree * strength * (1 + eta))
    u = p.pilot
    v = np.ones_like(u)
    for _ in range(14):
        g = _grad(u, scale)
        # Jacobi with reflected neighbours at the faces. v stays in [0,1].
        neighbours = degree * v - _adjoint(_grad(v, scale), scale)
        v = (1 + rho2 * neighbours) / (1 + rho2 * degree + np.einsum("i...,i...->...", g, g) / k2)
        penalty = _adjoint((v * v + eta) * g, scale)
        u = _step(p, u, strength * penalty, step, anchor)
    return u


def _conductivity(pilot, scale, kappa):
    """Return (I - J/(tr J + κ²))² with smoothed gradient outer products J.

    The eigenvalues lie in (0,1]. For rank-one J the two tangent eigenvalues
    equal one and normal conduction falls as contrast increases.
    """
    g = _grad(gaussian_filter(pilot, 0.55 * scale), scale)
    j = np.empty((3, 3, *pilot.shape), dtype=pilot.dtype)
    for a in _AXES:
        for b in range(a, 3):
            j[a, b] = j[b, a] = gaussian_filter(g[a] * g[b], 0.85 * scale)
    j /= -(j[0, 0] + j[1, 1] + j[2, 2] + kappa**2)
    for i in _AXES:
        j[i, i] += 1
    return np.einsum("ij...,jk...->ik...", j, j)


def tensor(p):
    """F(u) + λ/2 sum(Duᵀ T Du) with a fixed pilot-guided diffusion tensor T."""
    scale = _scale(p)
    bound = float(p.bound)
    anchor = _anchor(p, scale)
    strength = bound * 0.13
    step = 1 / (bound + strength * 4 * float(scale @ scale))
    u = p.pilot
    conductivity = _conductivity(u, scale, max(0.010, 0.30 * float(p.sigma)))
    for _ in range(12):
        flux = np.einsum("ij...,j...->i...", conductivity, _grad(u, scale))
        penalty = _adjoint(flux, scale)
        u = _step(p, u, strength * penalty, step, anchor)
    return u


MODELS = {"tgv": tgv, "phase": phase, "tensor": tensor}
