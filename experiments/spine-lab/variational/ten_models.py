"""Deterministic recipes for scalar reconstruction in the reference frame."""

import numpy as np
import ten_core
import ten_motion
import ten_pde
import ten_spectral
import ten_statistics
import weave

MODELS = {**ten_pde.MODELS, **ten_spectral.MODELS, **ten_statistics.MODELS, **ten_motion.MODELS}
METHODS = ("linear", "fusion", *MODELS)


def estimate(problem, method):
    if method == "linear":
        return problem.initial
    if method == "fusion":
        return problem.pilot
    if method not in MODELS:
        raise ValueError("Unknown recipe")
    x = MODELS[method](problem)
    if (
        x.shape != problem.pilot.shape
        or not np.isfinite(x).all()
        or x.min() < -0.080001
        or x.max() > 1.080001
    ):
        raise ValueError(f"Invalid volume from {method}")
    return x


def reconstruct(reference, others, method, *, hidden=()):
    p = ten_core.prepare(reference, others, hidden=hidden)
    x = estimate(p, method)
    return weave.Result(
        *(np.moveaxis(v, 0, -1) for v in (p.initial, x, p.coverage)),
        p.affine,
        np.moveaxis(p.project(x), 0, -1),
    )
