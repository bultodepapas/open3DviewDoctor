"""Continuous test objects. Acquisition sampling never calls a reconstruction solver."""

import numpy as np
import weave_trial as classic
from elastic import Slab
from scipy.spatial.transform import Rotation
from scipy.special import ndtr

from trasluz.core.volume import Volume

NEW = ("twist", "shell", "rician", "parallel")
CASES = (*classic.CASES, *NEW)
CONTROLS = ("blank", "noise_only")
MIDDLE = classic.MIDDLE


def scene(seed, case):
    if case in classic.CASES:
        ref, other, truth, clean = classic.scene(seed, case)
        return ref, [other], truth, clean
    if case not in NEW + CONTROLS:
        raise ValueError("Unknown shape")
    rng = np.random.default_rng([seed, 1819])
    centre = rng.uniform(-1.1, 1.1, 3)
    phase = rng.uniform(-0.6, 0.6)

    def field(x, y, z):
        if case in CONTROLS:
            return np.full_like(x, 0.12)
        x, y, z = x - centre[0], y - centre[1], z - centre[2]
        u = x - 1.85 * np.sin(0.42 * z + phase)
        v = y - 1.05 * np.cos(0.31 * z + phase)
        a = 0.24 * z + phase
        f = u * np.cos(a) - v * np.sin(a)
        g = v * np.cos(a) + u * np.sin(a)
        radius = 5.8 * np.sqrt((f / 6.5) ** 2 + (g / 3.85) ** 2 + (z / 8.1) ** 2)
        obj = ndtr((5.8 - radius) / 0.32)
        if case == "shell":
            obj -= ndtr((4.1 - radius) / 0.32)
        return 0.12 + 0.73 * obj

    primary = classic._grid(False)
    fine = primary.affine.copy()
    fine[:3, 2] /= classic.FACTOR
    latent = Volume(np.zeros((25, 25, 25)), fine)
    truth = latent.with_data(field(*classic._points(latent).T).reshape(latent.shape))

    def acquire(grid):
        clean = classic._average(field, classic._points(grid), grid.direction[:, 2]).reshape(
            grid.shape
        )
        sigma = {"noise_only": 0.07, "blank": 0.0, "rician": 0.074}.get(case, 0.028)
        data = clean + sigma * rng.standard_normal(grid.shape)
        if case == "rician":
            data = np.hypot(data, sigma * rng.standard_normal(grid.shape))
        return Slab(grid.with_data(data), classic.THICKNESS, 1.0, sigma), clean

    reference, clean = acquire(primary)
    others = []
    if case != "parallel":
        other = classic._grid(True)
        mat = other.affine.copy()
        mat[:3] = Rotation.from_euler("xyz", [16, -11, 9], degrees=True).as_matrix() @ mat[:3]
        others.append(acquire(Volume(np.zeros(other.shape), mat))[0])
    return reference, others, truth, clean
