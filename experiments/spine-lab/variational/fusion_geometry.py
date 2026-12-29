"""Leave-one-out robust geometric regression from observed, displaced surface sites."""

import numpy as np
from conditional import dot
from cross_read import chart


def neighbourhood(edges, n, valid):
    """At most three connected edges without crossing a lock or sharp normal break."""
    island = edges[valid][:, valid].copy()
    row, col = island.nonzero()
    island.data = (dot(n[valid][row], n[valid][col]) > 0.83).astype(float)
    island.eliminate_zeros()
    island.setdiag(1.0)
    reach = (island @ island @ island).tocsr()
    reach.setdiag(0.0)
    reach.eliminate_zeros()
    return reach


def fit(edges, n, points, valid, estimate, weight):
    """Fit heights in the tangent plane, excluding the anchor from its own prediction.

    Returns the intercept, residual scatter, effective sample count, ridge leverage
    and a quadratic curvature estimate. A zero count denotes inadequate support.
    """
    result = np.zeros((len(points), 5))
    ids = np.flatnonzero(valid)
    if len(ids) < 8:
        return result
    reach = neighbourhood(edges, n, valid)
    u, v = chart(n[ids])
    target = points + estimate[:, None] * n
    for start in range(0, len(ids), 384):
        end = min(len(ids), start + 384)
        ix = ids[start:end]
        sub = reach[start:end]
        size = np.diff(sub.indptr)
        if not size.max():
            continue
        row, col = sub.nonzero()
        slots = np.arange(len(row)) - np.repeat(sub.indptr[:-1], size)
        at = row, slots
        i, j = ix[row], ids[col]
        diff = target[j] - points[i]
        x, y, z = dot(diff, u[start:end][row]), dot(diff, v[start:end][row]), dot(diff, n[i])
        radius = x * x + y * y
        shape = len(ix), int(size.max())
        design = np.zeros((*shape, 6))
        design[at] = np.column_stack((np.ones_like(x), x, y, x * x / 2, x * y, y * y / 2))
        h = np.zeros(shape)
        h[at] = z
        w = np.zeros(shape)
        w[at] = np.minimum(1, weight[j]) * np.exp(-radius / 7 - 4 * (1 - dot(n[i], n[j])))
        w[at] *= (np.abs(z) < 1.65) & (radius < 15.0)
        base = w.copy()
        ridge = np.diag([1.0e-8, 0.05, 0.05, 0.26, 0.18, 0.26])
        for _ in range(2):
            xw = design.transpose(0, 2, 1) * w[:, None, :]
            gram = xw @ design + ridge
            rhs = xw @ h[..., None]
            coeff = np.linalg.solve(gram, rhs)
            residual = h - (design @ coeff)[:, :, 0]
            robust = 1 / (1 + (residual / 0.15) ** 2)
            if _ == 0:
                w = base * robust
        mass = np.maximum(w.sum(1), 1.0e-12)
        effective = mass**2 / np.maximum(np.sum(w * w, axis=1), 1.0e-12)
        spread = np.sqrt(np.sum(w * residual**2, axis=1) / mass)
        leverage = np.linalg.inv(gram)[:, 0, 0]
        curvature = -0.5 * (coeff[:, 3, 0] + coeff[:, 5, 0])
        good = (effective >= 6) & (leverage < 1.20) & (np.abs(coeff[:, 0, 0]) < 1.4)
        result[ix[good]] = np.column_stack(
            (coeff[:, 0, 0], spread, effective, leverage, curvature)
        )[good]
    if not np.isfinite(result).all():
        raise ValueError("Invalid tangent fit")
    return result
