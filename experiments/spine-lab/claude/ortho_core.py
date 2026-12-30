"""Claude Ortho: one latent volume observed by every thick-slice stack.

Each acquired pixel is a linear functional of one latent field: a point sample
at the acquired pixel centre, averaged across the slice thickness. All stacks
share the latent field. The reference stack fixes the lattice and the intensity
scale. The others carry a smooth gain and a local error. Units are millimetres.

This is a lab model for pictures. It carries no clinical validation.
"""

from dataclasses import dataclass, replace

import numpy as np
from scipy import sparse
from scipy.signal import resample
from scipy.sparse.linalg import LinearOperator, cg


@dataclass(frozen=True)
class Stack:
    """Planes along the last array axis. `affine` maps array index to millimetres."""

    name: str
    data: np.ndarray
    affine: np.ndarray
    thickness: float
    contrast: str = "T2"
    shifts: np.ndarray | None = None  # optional world translation of each plane, in mm

    def __post_init__(self):
        a = np.asarray(self.affine, dtype=float)
        if (
            self.data.ndim != 3
            or a.shape != (4, 4)
            or not np.isfinite(a).all()
            or abs(np.linalg.det(a[:3, :3])) < 1e-9
            or not 0 < self.thickness < np.inf
        ):
            raise ValueError("Invalid stack")

    @property
    def spacing(self):
        return np.linalg.norm(self.affine[:3, :3], axis=0)

    def moved(self, rigid):
        """Apply a world-space rigid correction to every plane."""
        return replace(self, affine=np.asarray(rigid, dtype=float) @ self.affine)


@dataclass(frozen=True)
class Grid:
    shape: tuple
    affine: np.ndarray

    @property
    def spacing(self):
        return np.linalg.norm(self.affine[:3, :3], axis=0)

    @property
    def size(self):
        return int(np.prod(self.shape))


# ---------------------------------------------------------------- acquisition


def acquired_matrix(data, factor=5.0):
    """Estimate the sampled k-space width of zero-filled planes, per in-plane axis.

    Scanners often interpolate a plane by padding its spectrum with zeros. The
    padded band holds no measurement. Return the even number of samples per axis
    whose mean power exceeds `factor` times the floor of the outer spectrum.
    """
    d = np.nan_to_num(np.asarray(data, dtype=float))
    power = (np.abs(np.fft.fft2(d, axes=(0, 1))) ** 2).mean(axis=2)
    out = []
    for axis in (0, 1):
        p = power.mean(axis=1 - axis)
        n = len(p)
        half = 0.5 * (p[1 : n // 2] + p[: -(n // 2) : -1][: n // 2 - 1])
        floor = np.median(half[-max(4, n // 20) :])
        above = np.flatnonzero(half > factor * floor)
        cut = int(above.max()) + 2 if len(above) else n // 2
        out.append(int(min(n, 2 * int(np.ceil(1.05 * cut)))))
    return tuple(out)


def deinterpolate(stack, matrix=None):
    """Return the planes on their sampled matrix, with index 0 kept in place.

    Fourier resampling removes only the zero-padded band. Pixels become close to
    independent measurements, which a white-noise likelihood assumes.
    """
    m = matrix or acquired_matrix(stack.data)
    n = stack.data.shape[:2]
    if m[0] >= n[0] and m[1] >= n[1]:
        return stack
    hidden = ~np.isfinite(stack.data).all(axis=(0, 1))
    d = np.nan_to_num(stack.data.astype(float))
    for axis in (0, 1):
        if m[axis] < n[axis]:
            d = resample(d, m[axis], axis=axis)
    d = d.astype("f")
    d[:, :, hidden] = np.nan
    a = stack.affine.copy()
    a[:3, 0] *= n[0] / d.shape[0]
    a[:3, 1] *= n[1] / d.shape[1]
    return replace(stack, data=d, affine=a)


def reinterpolate(plane, shape):
    """Zero-fill a predicted plane back to the scanner's displayed matrix."""
    out = np.asarray(plane, dtype=float)
    for axis in (0, 1):
        if shape[axis] != out.shape[axis]:
            out = resample(out, shape[axis], axis=axis)
    return out


def noise(data, floor=None):
    """Robust white-noise scale from mixed second differences inside each plane.

    For independent pixels the mixed difference has twice the pixel deviation.
    Additive row and column trends cancel. Empty background would bias the
    median, so only quadruples whose mean exceeds `floor` count. The default
    floor is a tenth of the 99th percentile.
    """
    d = np.asarray(data, dtype=float)
    d = d[:, :, np.isfinite(d).all(axis=(0, 1))]
    mixed = d[1:, 1:] - d[1:, :-1] - d[:-1, 1:] + d[:-1, :-1]
    mean = 0.25 * (d[1:, 1:] + d[1:, :-1] + d[:-1, 1:] + d[:-1, :-1])
    level = 0.1 * np.percentile(d, 99) if floor is None else floor
    tissue = mean > level
    if not tissue.any():
        tissue = np.ones(mean.shape, bool)
    return float(np.median(np.abs(mixed[tissue])) / (2 * 0.67449))


# ------------------------------------------------------------------- geometry


def grid_along(stack, pitch, low=None, high=None, pad=0.5):
    """An isotropic lattice aligned with a stack's axes.

    `low` and `high` bound the in-plane index range. The lattice extends half a
    slice thickness, scaled by `pad`, beyond the first and last plane centres.
    """
    n = np.array(stack.data.shape)
    sp = stack.spacing
    lo = np.array([0.0, 0.0, -pad * stack.thickness / sp[2]])
    hi = np.array([n[0] - 1.0, n[1] - 1.0, n[2] - 1 + pad * stack.thickness / sp[2]])
    if low is not None:
        lo[:2] = low
    if high is not None:
        hi[:2] = high
    extent = (hi - lo) * sp
    shape = tuple(int(v) for v in np.ceil(extent / pitch - 1e-9) + 1)
    a = np.eye(4)
    a[:3, :3] = stack.affine[:3, :3] / sp * pitch
    centre = stack.affine[:3, :3] @ (0.5 * (lo + hi)) + stack.affine[:3, 3]
    a[:3, 3] = centre - a[:3, :3] @ (0.5 * (np.array(shape) - 1))
    return Grid(shape, a)


def grid_on(stack, low, high, steps, pad=0.5):
    """A lattice whose in-plane nodes are the stack's own pixel centres.

    `low` and `high` are inclusive integer pixel bounds. `steps` nodes divide
    each plane spacing. A plane centre always falls on a node. The reference
    stack then needs no in-plane interpolation.
    """
    low, high = np.asarray(low, dtype=int), np.asarray(high, dtype=int)
    extra = int(np.ceil(pad * stack.thickness / stack.spacing[2] * steps))
    depth = (stack.data.shape[2] - 1) * steps + 1 + 2 * extra
    shape = (int(high[0] - low[0] + 1), int(high[1] - low[1] + 1), depth)
    scale = np.diag([1.0, 1.0, 1.0 / steps, 1.0])
    shift = np.eye(4)
    shift[:3, 3] = [low[0], low[1], -extra / steps]
    return Grid(shape, stack.affine @ shift @ scale)


def linear_start(stack, grid):
    """Linear interpolation of the finite planes on a lattice built by `grid_on`."""
    to_stack = np.linalg.inv(stack.affine) @ grid.affine
    if not np.allclose(to_stack[:3, :3], np.diag(np.diag(to_stack[:3, :3])), atol=1e-6):
        raise ValueError("Lattice is not aligned with the stack")
    low = np.rint(to_stack[:2, 3]).astype(int)
    depth = to_stack[2, 2] * np.arange(grid.shape[2]) + to_stack[2, 3]
    planes = np.flatnonzero(np.isfinite(stack.data).all(axis=(0, 1)))
    j = np.clip(np.searchsorted(planes, depth), 1, len(planes) - 1)
    t = np.clip((depth - planes[j - 1]) / (planes[j] - planes[j - 1]), 0, 1).astype("f")
    d = stack.data[low[0] : low[0] + grid.shape[0], low[1] : low[1] + grid.shape[1]]
    return (1 - t) * d[:, :, planes[j - 1]] + t * d[:, :, planes[j]]


def rigid(params, centre):
    """Rotation vector in radians about `centre`, then a translation in mm."""
    w = np.asarray(params[:3], dtype=float)
    t = np.asarray(params[3:], dtype=float)
    angle = np.linalg.norm(w)
    k = np.zeros((3, 3))
    if angle > 0:
        x, y, z = w / angle
        k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    r = np.eye(3) + np.sin(angle) * k + (1 - np.cos(angle)) * (k @ k)
    out = np.eye(4)
    out[:3, :3] = r
    out[:3, 3] = np.asarray(centre) - r @ np.asarray(centre) + t
    return out


def footprint(stack, grid, thickness=None, area=False):
    """Midpoint quadrature offsets in stack index units.

    A de-interpolated pixel is a point sample of a band-limited plane, so the
    default footprint is a line across the slice. `area` also averages over the
    pixel, for stacks that were never de-interpolated.
    """
    sp, h = stack.spacing, float(np.min(grid.spacing))
    t = stack.thickness if thickness is None else thickness
    counts = [1, 1]
    if area:
        counts = [max(1, int(np.ceil(sp[i] / h - 0.25))) for i in (0, 1)]
    counts.append(max(2, int(np.ceil(1.5 * t / h))))
    widths = (1.0, 1.0, t / sp[2])
    axes = [(np.arange(c) + 0.5) / c * w - 0.5 * w for c, w in zip(counts, widths, strict=True)]
    return np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)


def rows(stack, grid, index, thickness=None, block=40000):
    """Sparse rows that average the latent lattice over each pixel footprint.

    `index` holds integer or fractional stack indices, one row each. A row whose
    footprint leaves the lattice is returned empty and flagged invalid.
    """
    index = np.asarray(index, dtype=float).reshape(-1, 3)
    offsets = footprint(stack, grid, thickness)
    to_grid = np.linalg.inv(grid.affine) @ stack.affine
    shape = np.array(grid.shape)
    strides = np.array([shape[1] * shape[2], shape[2], 1])
    parts, valid = [], np.zeros(len(index), bool)
    corners = np.stack(np.meshgrid([0, 1], [0, 1], [0, 1], indexing="ij"), -1).reshape(-1, 3)
    for start in range(0, len(index), block):
        q = index[start : start + block, None, :] + offsets[None]
        p = q @ to_grid[:3, :3].T + to_grid[:3, 3]
        if stack.shifts is not None:
            plane = np.rint(index[start : start + block, 2]).astype(int)
            p = p + (stack.shifts[plane] @ np.linalg.inv(grid.affine)[:3, :3].T)[:, None, :]
        inside = ((p >= 0) & (p <= shape - 1)).all(axis=(1, 2))
        valid[start : start + block] = inside
        p = p[inside]
        if not len(p):
            continue
        base = np.minimum(np.floor(p).astype(np.int64), shape - 2)
        frac = p - base
        weight = np.ones((*p.shape[:2], 8))
        column = np.zeros((*p.shape[:2], 8), np.int64)
        for c, corner in enumerate(corners):
            weight[:, :, c] = np.prod(np.where(corner, frac, 1 - frac), axis=2)
            column[:, :, c] = (base + corner) @ strides
        row = np.repeat(start + np.flatnonzero(inside), offsets.shape[0] * 8)
        part = sparse.coo_matrix(
            ((weight / len(offsets)).ravel().astype("f"), (row, column.ravel())),
            shape=(len(index), grid.size),
        ).tocsr()
        part.sum_duplicates()
        part.eliminate_zeros()
        parts.append(part)
    if not parts:
        return sparse.csr_matrix((len(index), grid.size), dtype="f"), valid
    total = parts[0]
    for part in parts[1:]:
        total = total + part
    return total.tocsr(), valid


def voxels(stack, planes=None):
    n0, n1, n2 = stack.data.shape
    k = np.arange(n2) if planes is None else np.asarray(planes)
    return np.stack(np.meshgrid(np.arange(n0), np.arange(n1), k, indexing="ij"), -1).reshape(-1, 3)


# ---------------------------------------------------------------------- model


@dataclass
class Block:
    """Observed pixels of one stack, restricted to complete footprints."""

    name: str
    a: sparse.csr_matrix
    at: sparse.csr_matrix
    y: np.ndarray
    index: np.ndarray
    sigma: float | np.ndarray
    gain: np.ndarray
    basis: np.ndarray | None = None
    coefficient: np.ndarray | None = None
    weight: np.ndarray | None = None
    frozen: bool = False

    def predict(self, x):
        return self.gain * (self.a @ x.ravel())

    @property
    def precision(self):
        """Per-row precision, including any robust down-weighting."""
        w = self.gain**2 / self.sigma**2
        return w if self.weight is None else w * self.weight


def polynomial(index, shape, degree=2):
    """Low-order terms in normalised stack coordinates, for smooth coil shading."""
    u = 2 * index / np.maximum(np.array(shape) - 1, 1) - 1
    cols = [np.ones(len(u))]
    for total in range(1, degree + 1):
        for i in range(total + 1):
            for j in range(total - i + 1):
                cols.append(u[:, 0] ** i * u[:, 1] ** j * u[:, 2] ** (total - i - j))
    return np.stack(cols, axis=1)


def observe(stack, grid, *, sigma=None, degree=2, thickness=None):
    """Build the block of a stack from its finite planes."""
    planes = np.flatnonzero(np.isfinite(stack.data).all(axis=(0, 1)))
    index = voxels(stack, planes)
    centre = index @ (np.linalg.inv(grid.affine) @ stack.affine)[:3, :3].T
    centre += (np.linalg.inv(grid.affine) @ stack.affine)[:3, 3]
    near = ((centre > -1) & (centre < np.array(grid.shape))).all(axis=1)
    index = index[near]
    a, valid = rows(stack, grid, index, thickness)
    a, index = a[valid], index[valid]
    y = stack.data[tuple(index.T)].astype("f")
    s = noise(stack.data) if sigma is None else sigma
    basis = polynomial(index, stack.data.shape, degree).astype("f") if degree else None
    return Block(stack.name, a, a.T.tocsr(), y, index, float(s), np.ones(len(y), "f"), basis)


def gradient(x, shape):
    v = x.reshape(shape)
    out = np.zeros((3, *shape), dtype=v.dtype)
    out[0, :-1] = v[1:] - v[:-1]
    out[1, :, :-1] = v[:, 1:] - v[:, :-1]
    out[2, :, :, :-1] = v[:, :, 1:] - v[:, :, :-1]
    return out


def divergence_t(g):
    """Transpose of `gradient`."""
    out = np.zeros(g.shape[1:], dtype=g.dtype)
    out[:-1] -= g[0, :-1]
    out[1:] += g[0, :-1]
    out[:, :-1] -= g[1, :, :-1]
    out[:, 1:] += g[1, :, :-1]
    out[:, :, :-1] -= g[2, :, :, :-1]
    out[:, :, 1:] += g[2, :, :, :-1]
    return out.ravel()


def edge_weights(x, shape, scale, nu, axes=(1.0, 1.0, 1.0)):
    """Conditional precision of each gradient component.

    The prior is an isotropic Student-t in the metric `axes`, which multiplies
    the squared lattice differences along each array axis. `nu = inf` gives the
    Gaussian prior with deviation `scale` per lattice step. A small in-plane
    entry lets fine in-plane detail persist across a gap between planes. An
    isotropic quadratic prior would erase it there, because its interpolant is
    harmonic.
    """
    a = np.asarray(axes, dtype="f").reshape(3, 1, 1, 1)
    if not np.isfinite(nu):
        return np.broadcast_to(a / scale**2, (3, *shape)).astype("f")
    g = gradient(x, shape)
    return (a * ((nu + 3) / (nu * scale**2 + (a * g * g).sum(axis=0)))).astype("f")


@dataclass
class Fit:
    x: np.ndarray
    weights: np.ndarray
    iterations: int
    blocks: list


def normal_operator(blocks, shape, weights, ridge):
    n = int(np.prod(shape))

    def apply(v):
        v = v.astype("f", copy=False)
        out = ridge * v
        for b in blocks:
            out = out + b.at @ (b.precision * (b.a @ v))
        return out + divergence_t(weights * gradient(v, shape))

    diagonal = np.full(n, ridge, dtype="f")
    for b in blocks:
        diagonal += b.at @ (b.precision * (b.a @ np.ones(n, "f")))
    w = weights
    lap = w[0] + w[1] + w[2]
    lap[1:] += w[0, :-1]
    lap[:, 1:] += w[1, :, :-1]
    lap[:, :, 1:] += w[2, :, :, :-1]
    diagonal += lap.ravel()
    return LinearOperator((n, n), matvec=apply, dtype="f"), diagonal


def solve(
    blocks,
    grid,
    *,
    scale=0.03,
    nu=np.inf,
    rounds=1,
    inner=60,
    start=None,
    ridge=1e-3,
    tol=1e-4,
    extra=None,
    weights=None,
    robust=None,
    axes=(1.0, 1.0, 1.0),
):
    """Maximum a posteriori field by reweighted conjugate gradients.

    `extra` adds a right-hand side term, used when drawing posterior samples.
    Fixed `weights` skip the reweighting and solve one linear system.
    `robust` gives the degrees of freedom of a Student-t residual model with
    each row's own scale.
    """
    shape, n = grid.shape, grid.size
    x = np.zeros(n, "f") if start is None else start.astype("f").ravel().copy()
    total = 0
    w = weights
    for r in range(rounds):
        if robust is not None and weights is None and (r > 0 or start is not None):
            for b in blocks:
                e = b.predict(x) - b.y
                b.weight = ((robust + 1) / (robust + (e / b.sigma) ** 2)).astype("f")
        rhs = np.zeros(n, "f")
        for b in blocks:
            rhs += b.at @ (b.precision / b.gain * b.y)
        if extra is not None:
            rhs = rhs + extra.ravel()
        if weights is None:
            w = edge_weights(x, shape, scale, np.inf if r == 0 and start is None else nu, axes)
        op, diagonal = normal_operator(blocks, shape, w, ridge)
        pre = LinearOperator((n, n), matvec=lambda v, d=diagonal: v / d, dtype="f")
        count = [0]
        x, _ = cg(
            op,
            rhs,
            x0=x,
            rtol=tol,
            maxiter=inner,
            M=pre,
            callback=lambda _, c=count: c.__setitem__(0, c[0] + 1),
        )
        x = x.astype("f")
        total += count[0]
        if weights is not None or (not np.isfinite(nu) and robust is None):
            break
    return Fit(x.reshape(shape), w, total, blocks)


def fit_gain(block, x, ridge=1e-3):
    """Least-squares smooth multiplicative shading against the current field."""
    if block.basis is None or block.frozen:
        return block
    p = block.a @ x.ravel()
    w = np.ones(len(p)) if block.weight is None else block.weight
    design = block.basis * p[:, None]
    lhs = design.T @ (design * w[:, None])
    lhs = lhs + ridge * np.trace(lhs) / len(lhs) * np.eye(len(lhs))
    prior = np.zeros(len(lhs))
    prior[0] = 1
    pull = ridge * np.trace(lhs) / len(lhs) / (1 + ridge)
    coefficient = np.linalg.solve(lhs, design.T @ (w * block.y) + pull * prior)
    block.coefficient = coefficient
    block.gain = np.clip(block.basis @ coefficient, 0.2, 5).astype("f")
    return block


def reconstruct(blocks, grid, *, reference=0, passes=3, start=None, **options):
    """Alternate the field and the shading of every non-reference stack."""
    quick = {**options, "nu": np.inf, "rounds": 1, "robust": None}
    fit = solve(blocks[reference : reference + 1], grid, start=start, **quick)
    for _ in range(passes):
        for i, b in enumerate(blocks):
            if i != reference:
                fit_gain(b, fit.x)
        fit = solve(blocks, grid, start=fit.x, **quick)
    if np.isfinite(options.get("nu", np.inf)) or options.get("robust") is not None:
        fit = solve(blocks, grid, start=fit.x, **options)
        for i, b in enumerate(blocks):
            if i != reference:
                fit_gain(b, fit.x)
    return fit


def sample(blocks, grid, fit, rng, **options):
    """One draw from the Gaussian posterior conditional on the edge weights.

    Perturb every datum by its noise and every prior factor by its own
    deviation, then solve the same normal equations.
    """
    shape = grid.shape
    extra = np.zeros(grid.size, "f")
    for b in blocks:
        extra += b.at @ (np.sqrt(b.precision) * rng.standard_normal(len(b.y)).astype("f"))
    z = rng.standard_normal((3, *shape)).astype("f") * np.sqrt(fit.weights)
    extra += divergence_t(z)
    extra += np.sqrt(options.get("ridge", 1e-3)) * rng.standard_normal(grid.size).astype("f")
    opts = {k: v for k, v in options.items() if k in ("inner", "ridge", "tol")}
    return solve(blocks, grid, weights=fit.weights, start=fit.x, extra=extra, **opts).x


def register(stack, grid, x, gain=1.0, *, count=20000, seed=0, thickness=None):
    """Rigid pose of a stack that best explains its pixels from a fixed field.

    Use a field reconstructed without this stack. Returns the world correction
    and the root mean square residual before and after.
    """
    from scipy.optimize import least_squares

    rng = np.random.default_rng(seed)
    planes = np.flatnonzero(np.isfinite(stack.data).all(axis=(0, 1)))
    index = voxels(stack, planes)
    _, valid = rows(stack, grid, index, thickness)
    index = index[valid]
    if len(index) > count:
        index = index[rng.choice(len(index), count, replace=False)]
    y = stack.data[tuple(index.T)].astype(float)
    centre = stack.affine[:3, :3] @ index.mean(axis=0) + stack.affine[:3, 3]
    flat = x.ravel().astype(float)
    g = np.broadcast_to(np.asarray(gain, dtype=float), y.shape)

    def residual(params):
        moved = stack.moved(rigid(params * unit, centre))
        a, ok = rows(moved, grid, index, thickness)
        p = a @ flat
        scale = (p[ok] @ (y[ok] / g[ok])) / max(p[ok] @ p[ok], 1e-12)
        return np.where(ok, g * scale * p - y, 0.0)

    unit = np.array([0.01, 0.01, 0.01, 1.0, 1.0, 1.0])
    first = residual(np.zeros(6))
    result = least_squares(
        residual,
        np.zeros(6),
        diff_step=0.05,
        loss="soft_l1",
        f_scale=3 * np.median(np.abs(first)) + 1e-6,
        max_nfev=60,
    )
    return (
        rigid(result.x * unit, centre),
        float(np.sqrt(np.mean(first**2))),
        float(np.sqrt(np.mean(residual(result.x) ** 2))),
        result.x * unit,
    )
