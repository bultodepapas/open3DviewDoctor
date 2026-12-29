"""Box-constrained Huber regression of normal offsets on the surface graph.

The loss follows Huber (https://doi.org/10.1214/aoms/1177703732). For graph
regularization see Pang and Cheung (https://doi.org/10.1109/TIP.2017.2651400).
The weights below are empirical choices for the synthetic 1 mm starting grid.
"""

import numpy as np
from elastic import BOUND

RADIUS = 0.20  # mm, residual at which a vote's influence saturates
TENSION = 0.20
BOUNDARY = 0.02
RIDGE = 0.02


def solve(edges, evidence, allowed):
    """Minimize sum_i w_i Huber(u_i - d_i) + RIDGE/2 ||u||² + edge energy.

    Each undirected edge contributes k A_ij (u_i - u_j)²/2. Use full tension
    between observations and lighter tension to a fixed neighbour. This keeps
    a hole in image coverage from acting like a strong vote for zero motion.
    Fixed points are eliminated and remain exactly zero. The box constraint
    participates in each update so neighbours see only feasible displacements.
    """
    free = allowed & (evidence.weight > 0)
    result = np.zeros(len(allowed))
    if not free.any():
        return result
    w = evidence.weight[free]
    d = evidence.shift[free]
    if not np.isfinite(w).all() or not np.isfinite(d).all():
        raise ValueError("Non-finite shell evidence")

    # elastic.graph supplies symmetric, nonnegative, inverse-square weights.
    coupling = TENSION * edges[free][:, free]
    fixed_degree = (edges @ (~free).astype(float))[free]
    q = RIDGE + BOUNDARY * fixed_degree + np.asarray(coupling.sum(axis=1)).ravel()
    blend = w / (w + q)
    cap = w * RADIUS
    limit = BOUND - 0.001
    u = np.clip(d, -limit, limit)
    # The initial update is at most 2*limit and successive updates shrink
    # by at least a fraction RIDGE/max(q). Allow extra steps for short edges.
    tolerance = RIDGE * 1e-7
    maximum = q.max()
    steps = 1 + int(np.ceil(maximum / RIDGE * np.log(2 * limit * maximum / tolerance)))
    for _ in range(steps):
        # Exact scalar minimizer for fixed neighbours. In the quadratic part
        # q*u = b + w*(d-u). Outside it, the last term saturates at ±cap.
        b = coupling @ u
        pull = np.clip(blend * (q * d - b), -cap, cap)
        updated = np.clip((b + pull) / q, -limit, limit)
        # The scalar minimizer is 1/q_i-Lipschitz in b_i. Jacobi contracts
        # since q_i exceeds the row sum by at least RIDGE. At the largest
        # error this bounds ||u-u*||_inf by max_i q_i |update_i| / RIDGE.
        if np.max(q * np.abs(updated - u)) <= tolerance:
            result[free] = updated
            return result
        u = updated
    raise ValueError("Robust shell solver did not converge")
