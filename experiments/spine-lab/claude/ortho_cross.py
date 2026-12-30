"""Replicate measurements where two thick planes intersect.

A plane of stack A and a plane of stack B share a bar: the line where they
meet, as wide as each slice is thick. Averaging A across B's thickness and B
across A's thickness measures the same bar twice. The pair needs no
interpolation between planes, so its disagreement is noise plus model error:
shading, contrast, residual pose and slice profile.
"""

import numpy as np
from scipy.ndimage import map_coordinates


def _frame(stack):
    step = stack.affine[:3, :3]
    return step / np.linalg.norm(step, axis=0), stack.affine[:3, 3]


def _sample(stack, plane, points):
    """Bilinear samples of one plane at world points lying in that plane."""
    if stack.shifts is not None:
        points = points - stack.shifts[plane]
    index = (points - stack.affine[:3, 3]) @ np.linalg.inv(stack.affine[:3, :3]).T
    n0, n1 = stack.data.shape[:2]
    inside = (
        (index[..., 0] >= 0)
        & (index[..., 0] <= n0 - 1)
        & (index[..., 1] >= 0)
        & (index[..., 1] <= n1 - 1)
    )
    values = map_coordinates(
        stack.data[:, :, plane], [index[..., 0], index[..., 1]], order=1, mode="nearest"
    )
    return values, inside


def crosses(a, b, least=0.5):
    """Whether the planes of two stacks meet at a usable angle."""
    na, nb = _frame(a)[0][:, 2], _frame(b)[0][:, 2]
    return bool(np.linalg.norm(np.cross(na, nb)) >= least)


def bars(a, b, step=1.0, samples=5):
    """Paired bar averages for every pair of finite planes.

    Returns rows of (plane of a, plane of b, position along the bar, a, b,
    x, y, z), with the last three the bar centre in millimetres.
    """
    (ra, oa), (rb, ob) = _frame(a), _frame(b)
    na, nb = ra[:, 2], rb[:, 2]
    along = np.cross(na, nb)
    sine = np.linalg.norm(along)
    if sine < 0.5:
        raise ValueError("Planes are too close to parallel")
    along /= sine
    # Directions that cross the other slab while staying inside the own plane.
    in_a = nb - (nb @ na) * na
    in_a /= in_a @ nb
    in_b = na - (na @ nb) * nb
    in_b /= in_b @ na
    extent = max(
        np.linalg.norm(a.affine[:3, :3] @ np.array(a.data.shape)),
        np.linalg.norm(b.affine[:3, :3] @ np.array(b.data.shape)),
    )
    t = np.arange(-extent, extent, step)
    u = (np.arange(samples) + 0.5) / samples - 0.5
    rows = []
    finite_a = np.flatnonzero(np.isfinite(a.data).all(axis=(0, 1)))
    finite_b = np.flatnonzero(np.isfinite(b.data).all(axis=(0, 1)))
    for ka in finite_a:
        pa = oa + a.affine[:3, 2] * ka + (0 if a.shifts is None else a.shifts[ka])
        for kb in finite_b:
            pb = ob + b.affine[:3, 2] * kb + (0 if b.shifts is None else b.shifts[kb])
            # A point on both central planes, closest to the origin of stack a.
            m = np.array([na, nb, along])
            origin = np.linalg.solve(m, np.array([na @ pa, nb @ pb, along @ pa]))
            line = origin + t[:, None] * along
            va, ia = _sample(a, ka, line[:, None, :] + (u * b.thickness)[None, :, None] * in_a)
            vb, ib = _sample(b, kb, line[:, None, :] + (u * a.thickness)[None, :, None] * in_b)
            keep = ia.all(axis=1) & ib.all(axis=1)
            if keep.sum() < 10:
                continue
            rows.append(
                np.column_stack(
                    [
                        np.full(keep.sum(), ka),
                        np.full(keep.sum(), kb),
                        t[keep],
                        va.mean(axis=1)[keep],
                        vb.mean(axis=1)[keep],
                        line[keep],
                    ]
                )
            )
    return np.concatenate(rows) if rows else np.zeros((0, 8))


def agreement(pairs, floor=0.05):
    """Scale, correlation and robust disagreement of the paired bars."""
    x, y = pairs[:, 3], pairs[:, 4]
    keep = (x > floor) | (y > floor)
    x, y = x[keep], y[keep]
    slope = float(np.median(y / np.maximum(x, 1e-6)))
    for _ in range(5):
        r = y - slope * x
        w = 1 / (1 + (r / (1.4826 * np.median(np.abs(r)) + 1e-9)) ** 2)
        slope = float((w * x * y).sum() / (w * x * x).sum())
    r = y - slope * x
    order = np.argsort(x)
    curve = [
        (float(np.median(x[i])), float(np.median(y[i]) / slope)) for i in np.array_split(order, 10)
    ]
    return {
        "bars": len(x),
        "slope": slope,
        "correlation": float(np.corrcoef(x, y)[0, 1]),
        "robust_sd": float(1.4826 * np.median(np.abs(r)) / slope),
        "rms": float(np.sqrt(np.mean(r * r)) / slope),
        "signal_sd": float(np.std(x)),
        "curve": curve,
    }


def shading(pairs, other, degree=2, rounds=8):
    """Smooth gain of stack b relative to stack a, fitted on the bars alone.

    Bars need no interpolation between planes, so this fit cannot absorb
    interpolation error the way a fit against a reconstructed field can.
    Returns polynomial coefficients in the normalised index frame of `other`
    and the gain at each bar.
    """
    from ortho_core import polynomial

    index = (pairs[:, 5:8] - other.affine[:3, 3]) @ np.linalg.inv(other.affine[:3, :3]).T
    basis = polynomial(index, other.data.shape, degree)
    x, y = pairs[:, 3], pairs[:, 4]
    design = basis * x[:, None]
    weight = np.ones(len(x))
    for _ in range(rounds):
        lhs = design.T @ (design * weight[:, None])
        lhs += 1e-6 * np.trace(lhs) / len(lhs) * np.eye(len(lhs))
        coefficient = np.linalg.solve(lhs, design.T @ (weight * y))
        r = y - design @ coefficient
        weight = 1 / (1 + (r / (1.4826 * np.median(np.abs(r)) + 1e-9)) ** 2)
    return coefficient, np.clip(basis @ coefficient, 0.2, 5)


def plane_motion(ref, other, reach=2.0, step=2.0):
    """Translation of each plane of `other` that best matches its bars with `ref`.

    Planes of a multislice stack are excited at different times, so each may
    sit slightly off the rigid pose of its stack. Search each world axis in
    turn, twice, and keep a move only when the robust bar disagreement falls.
    """
    from dataclasses import replace

    n = other.data.shape[2]
    finite = np.flatnonzero(np.isfinite(other.data).all(axis=(0, 1)))
    base = bars(ref, other, step=step)
    _, gain = shading(base, other)
    slope = float(np.median(gain))
    shifts = np.zeros((n, 3)) if other.shifts is None else other.shifts.copy()

    def cost(plane, shift):
        data = np.full(other.data.shape, np.nan, "f")
        data[:, :, plane] = other.data[:, :, plane]
        trial = shifts.copy()
        trial[plane] = shift
        pairs = bars(ref, replace(other, data=data, shifts=trial), step=step)
        if len(pairs) < 30:
            return np.inf
        r = pairs[:, 4] / slope - pairs[:, 3]
        return 1.4826 * np.median(np.abs(r - np.median(r)))

    for plane in finite:
        best = cost(plane, shifts[plane])
        if not np.isfinite(best):
            continue
        for moves in (
            (
                -reach,
                -0.75 * reach,
                -0.5 * reach,
                -0.25 * reach,
                0.25 * reach,
                0.5 * reach,
                0.75 * reach,
                reach,
            ),
            (-0.2 * reach, -0.1 * reach, 0.1 * reach, 0.2 * reach),
        ):
            for axis in range(3):
                start = shifts[plane].copy()
                for move in moves:
                    trial = start.copy()
                    trial[axis] += move
                    value = cost(plane, trial)
                    if value < best * 0.995:
                        best, shifts[plane] = value, trial
    return shifts


def scale_field(points, residual, pitch=4.0, smooth=1.5, floor=0.0, empty=None):
    """Local scale of absolute residuals given at scattered points, as a function of position.

    Bin the absolute residual on a coarse lattice, blur numerator and count
    with the same Gaussian and convert the mean absolute deviation to a normal
    standard deviation. Cells that no point reached take `empty`, by default
    the mean over all points.
    """
    from scipy.ndimage import gaussian_filter

    r = np.abs(residual)
    low = points.min(axis=0) - pitch
    cell = np.floor((points - low) / pitch).astype(int)
    shape = cell.max(axis=0) + 2
    total, count = np.zeros(shape), np.zeros(shape)
    np.add.at(total, tuple(cell.T), r)
    np.add.at(count, tuple(cell.T), 1.0)
    total, count = gaussian_filter(total, smooth), gaussian_filter(count, smooth)
    everywhere = float(r.mean()) if empty is None else empty
    field = np.where(count > 0.05, total / np.maximum(count, 1e-9), everywhere)

    def scale(world):
        q = (np.asarray(world) - low) / pitch - 0.5
        value = map_coordinates(field, q.T, order=1, mode="nearest")
        return np.maximum(1.2533 * value, floor)

    return scale


def disagreement(pairs, slope, pitch=4.0, smooth=1.5, floor=0.0):
    """Local scale of the bar disagreement as a function of position.

    The result is the error of one stack as a predictor of what the other
    would see, model error included. `slope` may be one number or the gain at
    each bar.
    """
    return scale_field(pairs[:, 5:8], pairs[:, 4] / slope - pairs[:, 3], pitch, smooth, floor)


def three_cornered(ab, ac, bc):
    """Per-stack error variances from three pairwise disagreement variances.

    With independent errors, var(a - b) = va + vb. Three pairs determine three
    variances. A negative solution signals shared error or unequal supports.
    """
    return {
        "a": 0.5 * (ab + ac - bc),
        "b": 0.5 * (ab + bc - ac),
        "c": 0.5 * (ac + bc - ab),
    }
