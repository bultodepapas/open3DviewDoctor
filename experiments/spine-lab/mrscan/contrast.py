"""Toy signal model and robust, training-only intensity fitting. No clinical units for output."""

import numpy as np

# Illustrative effective (relative proton density, T1 ms, T2 ms). Never estimates.
PHANTOM = {
    "cortex": (0.24, 450, 1.5),
    "marrow": (0.83, 365, 82),
    "fluid": (1.0, 3500, 1350),
    "cord": (0.79, 825, 82),
    "muscle": (0.76, 880, 40),
    "organ": (0.84, 965, 77),
    "bowel": (0.78, 980, 68),
    "vessel": (0.17, 1220, 115),
    "rim": (0.64, 690, 37),
    "center": (0.91, 1010, 113),
}


def echo(timing, properties):
    tr, te = timing["tr_ms"], timing["te_ms"]
    ti = timing["inversion_ms"]
    pd, t1, t2 = properties
    if (
        not np.isfinite([tr, te, *ti, pd, t1, t2]).all()
        or not 0 < te < tr
        or not (0 <= pd <= 1 and t1 > 0 and t2 > 0)
        or (ti and (len(ti) != 1 or not 0 < ti[0] < tr - te))
    ):
        raise ValueError("Invalid pulse timing or material")
    longitudinal = (
        1 - np.exp(-tr / t1) if not ti else 1 - 2 * np.exp(-ti[0] / t1) + np.exp(-tr / t1)
    )
    return pd * longitudinal * np.exp(-te / t2)


def constants(row, levels, overrides=None):
    overrides = overrides or {}
    if set(overrides) - set(levels):
        raise ValueError("Unknown disc")
    units = {k: echo(row, p) for k, p in PHANTOM.items()}
    scale = max(map(abs, units.values()))
    pd, t1, t2 = PHANTOM["center"]
    units.pop("center")
    units.update({k: echo(row, (pd, t1, overrides.get(k, t2))) for k in levels})
    return np.array(list(units.values()), "f").astype(float) / max(scale, 1e-8)


def magnitude(signal, spacing, noise=0, bandwidth=1, seed=0):
    """Optional finite k-space aperture and single-channel complex noise."""
    if not 0 < bandwidth <= 1 or not 0 <= noise <= 1 or signal.ndim != 2:
        raise ValueError("Invalid readout")
    if bandwidth < 1:
        spectrum = np.fft.fft2(signal, norm="ortho")
        for axis, step in enumerate(spacing[:2]):
            f = np.abs(np.fft.fftfreq(signal.shape[axis], step))
            rolloff = np.clip((2 * step * f / bandwidth - 0.82) / 0.18, 0, 1)
            spectrum *= (0.5 + 0.5 * np.cos(np.pi * rolloff)).reshape(
                (-1, 1) if axis == 0 else (1, -1)
            )
        signal = np.fft.ifft2(spectrum, norm="ortho")
    if noise:
        rng = np.random.default_rng(seed)
        signal = signal + noise * (
            rng.normal(size=signal.shape) + 1j * rng.normal(size=signal.shape)
        )
    return np.abs(signal)


def robust(x, y, prior):
    """Huber IRLS for signed mixing followed by magnitude, shrunk to a shared prior."""
    coef = prior.astype(float)
    x = x.astype(float)
    for _ in range(5):
        pred = x @ coef
        w = np.minimum(1, 0.065 / np.maximum(1e-7, np.abs(np.abs(pred) - y)))
        target = np.where(pred < 0, -y, y)
        xt = x.T * w
        shrink = 55.0
        normal = xt @ x + np.eye(len(prior)) * shrink
        coef = np.linalg.solve(normal, xt @ target + shrink * prior)
        coef = np.sign(prior) * np.clip(np.sign(prior) * coef, 0, 1.20)
    return coef.astype("f")


def calibrate(x, signal, train, generic, n_levels):
    """Subsample *within* calibration centres. No even-plane signal enters this block."""
    i = np.flatnonzero(train)
    if not len(i):
        raise ValueError("No calibration support")
    i = i[:: max(1, len(i) // 200000)]
    a, b = x[i], signal[i]
    pooled = np.column_stack((a[:, :-n_levels], a[:, -n_levels:].sum(1)))
    joint = robust(pooled, b, generic[: 1 - n_levels] if n_levels > 1 else generic)
    shared = np.r_[joint[:-1], np.repeat(joint[-1], n_levels)]
    # Keep all other material amplitudes fixed in the paired experiment.
    local = shared.copy()
    core = a[:, -n_levels:]
    use = (core > 0.001).any(1)
    if use.any():
        intercept = a[use, :-n_levels] @ shared[:-n_levels]
        for j in range(n_levels):
            weight = core[use, j]
            if weight @ weight < 16:
                continue
            other = intercept + core[use] @ shared[-n_levels:] - weight * joint[-1]
            value = joint[-1]
            for _ in range(5):
                pred = other + weight * value
                w = np.minimum(1, 0.065 / np.maximum(1e-7, np.abs(np.abs(pred) - b[use])))
                y = np.where(pred < 0, -b[use], b[use]) - other
                estimate = ((w * weight) @ y + 35 * joint[-1]) / ((w * weight) @ weight + 35)
                phase = np.sign(generic[-1])
                value = phase * np.clip(phase * estimate, 0, 1.2)
            local[j - n_levels] = value
    return shared, local
