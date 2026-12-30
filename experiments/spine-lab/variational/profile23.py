"""Cross-validated competition between local image patterns, never tissue labels."""

import numpy as np
from scipy.special import ndtr

RADII = np.array([0.55, 0.8, 1.1, 1.5])
FAMILIES = ("compact", "ridge", "edge", "double")


def templates(xy):
    """All columns have a fixed centre. Candidate directions are unoriented."""
    r2 = np.sum(xy**2, axis=1, keepdims=True)
    theta = np.arange(8) * np.pi / 8
    normal = xy @ np.stack([np.cos(theta), np.sin(theta)])
    compact = -np.exp(-r2 / (2 * RADII**2))
    ridge = np.concatenate([-np.exp(-(normal**2) / (2 * s * s)) for s in RADII], axis=1)
    step = np.concatenate([ndtr(normal / s) for s in (0.5, 1.0)], axis=1)
    double = []
    for s, half in ((0.6, 0.65), (0.85, 0.95), (1.1, 1.25)):
        d = r2 + half**2
        double.append(
            -np.exp(-(d + 2 * half * normal) / (2 * s * s))
            - np.exp(-(d - 2 * half * normal) / (2 * s * s))
        )
    return compact, ridge, np.c_[step, -step], np.hstack(double)


def predict(train, background, dictionary, y):
    """Fit intercept, planar bias and a single nonnegative template gain per column."""
    a = background[train]
    if np.linalg.matrix_rank(a) < 3:
        raise ValueError("Degenerate crop")
    transform = np.linalg.pinv(a)
    base = background @ (transform @ y[train])
    features = dictionary - background @ (transform @ dictionary[train])
    f = features[train]
    amplitude = np.maximum(0, f.T @ (y[train] - base[train])) / np.maximum(1e-9, (f * f).sum(0))
    error = y[:, None] - base[:, None] - features * amplitude
    return (y - base) ** 2, error**2


def elongated(xy, y, basis):
    """Quadrupole of a Gaussian trough after projecting out drift and centring error."""
    r2 = np.sum(xy**2, axis=1)
    x, z = xy.T
    # Refit the null at finer scales. The two first derivatives absorb small
    # centring errors. No coordinate changes leave this nuisance regression.
    bank = np.exp(-0.5 * r2[:, None] / np.linspace(0.48, 1.7, 17) ** 2)
    inverse = np.linalg.pinv(basis)
    residual = y - basis @ (inverse @ y)
    centred = bank - basis @ (inverse @ bank)
    gain = -(residual @ centred) / np.linalg.norm(centred, axis=0)
    spot = bank[:, gain.argmax()]
    null = np.column_stack([basis, spot, spot * x, spot * z, spot * r2])
    quadrupole = np.column_stack([spot * (x * x - z * z), spot * 2 * x * z])

    def rss(a):
        b = y - a @ np.linalg.lstsq(a, y, rcond=None)[0]
        return b @ b

    # Scale by residual degrees of freedom. A heuristic veto, never a p-value.
    full = np.column_stack([null, quadrupole])
    residual_df = len(y) - full.shape[1]
    return (1 + 10 / residual_df) * rss(full) < rss(null)


def assess(image, uv, pitch, *, symmetry=True):
    """Use the existing 8-bit display crop, with uv measured from its outer edges."""
    y = np.asarray(image)
    p = np.asarray(pitch, dtype=float)
    q = np.asarray(uv, dtype=float)
    if (
        y.ndim != 2
        or y.dtype != np.uint8
        or p.shape != (2,)
        or q.shape != (2,)
        or not np.isfinite([p, q]).all()
        or np.any(p <= 0)
    ):
        raise ValueError("Invalid crop")
    dims = np.array(y.shape[::-1])
    if np.any(np.minimum(q, dims - q) * p < 4.0):
        return "incomplete"
    xy = (np.indices(y.shape)[::-1].reshape(2, -1).T + 0.5 - q) * p
    keep = (xy**2).sum(1) <= 16
    xy, y = xy[keep], y.ravel()[keep].astype(float) / 255
    fold = (xy[:, 0] >= 0).astype(int) + 2 * (xy[:, 1] >= 0)
    if np.min(np.bincount(fold, minlength=4)) < 8:
        return "incomplete"
    families = templates(xy)
    splits = np.cumsum([x.shape[1] for x in families])[:-1]
    basis = np.c_[np.ones(len(xy)), xy]
    dictionary = np.hstack(families)
    losses = np.zeros(len(FAMILIES))
    null = 0.0
    for k in range(4):
        train = fold != k
        base, errors = predict(train, basis, dictionary, y)
        null += base[~train].sum()
        # Select a variant using training pixels only, then score its omitted quadrant.
        for j, group in enumerate(np.split(errors, splits, axis=1)):
            chosen = group[train].sum(0).argmin()
            losses[j] += group[~train, chosen].sum()
    if null < len(y) * 0.025**2 or losses.min() > 0.65 * null:
        return "weak"
    first, second = np.argsort(losses)[:2]
    if losses[second] - losses[first] <= 0.07 * null:
        return "ambiguous"
    if symmetry and first == 0 and elongated(xy, y, basis):
        return "ambiguous"
    return FAMILIES[first]


def verdict(pair):
    if len(pair) != 2 or not set(pair) <= set(FAMILIES) | {"incomplete", "weak", "ambiguous"}:
        raise ValueError("Unknown image checks")
    if "incomplete" in pair:
        return "incomplete"
    if pair[0] == pair[1] == "compact":
        return "compact"
    if any(v in ("ridge", "edge", "double") for v in pair):
        return "competing"
    return "unresolved"
