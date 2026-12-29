"""Normal displacement from native, anisotropically blurred transitions and a thin shell."""

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import map_coordinates
from scipy.sparse import csr_matrix, diags
from scipy.sparse.csgraph import laplacian
from scipy.sparse.linalg import cg
from scipy.special import ndtr

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh

SAMPLES = np.linspace(-2.4, 2.4, 17)
CENTRES = np.linspace(-1.65, 1.65, 23)
BOUND = 0.8  # illustration edit limit in mm


@dataclass(frozen=True)
class Slab:
    image: Volume
    thickness: float
    scale: float
    noise: float

    @classmethod
    def prepare(cls, image, thickness):
        if (
            not np.allclose(image.direction.T @ image.direction, np.eye(3), atol=1e-5)
            or not 0 < thickness <= image.spacing[2] + 1e-4
            or min(image.shape) < 3
            or not np.isfinite(image.data).all()
        ):
            raise ValueError("Require finite, orthogonal, non-overlapping acquired planes")
        # Robust contrast and an empirical noise floor in the same intensity units.
        data = image.data.astype(float, copy=False)
        lo, hi = np.percentile(data, [1, 99])
        # Swapping the in-plane array axes and affine columns must not change a vote.
        estimates = [np.median(np.abs(np.diff(data, n=2, axis=axis))) for axis in (0, 1)]
        noise = np.mean(estimates) / (np.sqrt(6) * 0.67449)
        return cls(image, thickness, float(hi - lo), float(max(noise, 0.012 * (hi - lo))))


@dataclass(frozen=True)
class Evidence:
    shift: np.ndarray
    weight: np.ndarray


def match(profiles, sigma, scale, noise, *, wide=False):
    """Fit two unknown plateau levels independently at each candidate transition.

    Parallel transects in one acquired image. Reject the model if a linear
    brightness drift does almost as well, or its neighbours tell different stories.
    """
    if wide:
        # Trim the two extreme transects per position, pooling weak signal laterally.
        y = np.sort(profiles, axis=1)[:, 1:-1, :].mean(1)
    else:
        y = np.median(profiles, axis=1)
    scatter = np.median(np.abs(profiles - y[:, None, :]), axis=(1, 2))
    y -= y.mean(1, keepdims=True)
    ss = np.einsum("ij,ij->i", y, y)
    ramp = ss - (y @ SAMPLES) ** 2 / np.sum(SAMPLES**2)
    basis = ndtr((SAMPLES - CENTRES[:, None]) / sigma[:, None, None])
    basis -= basis.mean(2, keepdims=True)
    norm = np.einsum("ijk,ijk->ij", basis, basis)
    cross = np.einsum("ijk,ik->ij", basis, y)
    error = np.maximum(0, ss[:, None] - cross**2 / norm)
    i = np.arange(len(y))
    choice = error.argmin(axis=1)
    contrast = np.abs(cross[i, choice] / norm[i, choice])
    residual = error[i, choice]
    eps = np.finfo(float).eps * scale**2
    quality = 1 - residual / (ss + eps)
    gain = (ramp - residual) / (ss + eps)
    if wide:
        # Do not count interpolated samples as independent observations.
        # The two halves must support a step of the same sign.
        sides = profiles[:, [*range(4), *range(5, 9)]].reshape(len(y), 2, 4, -1)
        slope = sides[:, :, :, -3:].mean((2, 3)) - sides[:, :, :, :3].mean((2, 3))
        sign = np.sign(cross[i, choice])
        consistent = (slope * sign[:, None] > noise * 0.55).all(1)
        # A wide fallback is only for low contrast. Never reinterpret a strong,
        # rejected multi-edge profile as one weak step.
        consistent &= np.ptp(y, axis=1) < 3.8 * noise
        noise = noise * 0.5
        scatter = scatter * 0.40
    strength = contrast / (noise + scatter + np.sqrt(residual / len(SAMPLES)) + np.sqrt(eps))
    # Include two guard positions beyond the displacement search on either side.
    valid = (
        (choice >= 2)
        & (choice < len(CENTRES) - 2)
        & (quality > 0.79)
        & (gain > 0.045)
        & (strength > 2.6)
        & (contrast > 0.055 * scale)
    )
    if wide:
        valid = (
            (choice >= 2)
            & (choice < len(CENTRES) - 2)
            & (quality > 0.72)
            & (gain > 0.035)
            & (strength > 1.2)
            & consistent
        )
        weight = np.clip((quality - 0.6) / 0.5, 0, 0.6)
    else:
        weight = np.clip((quality - 0.7) / 0.23, 0, 1) * np.clip(strength / 5, 0, 1)
    return Evidence(CENTRES[choice], weight * valid)


def observe(view, points, normal, *, wide=False, matcher=match):
    """Intersect the local tangent with an acquired plane. Never interpolate across slices."""
    image = view.image
    shift, weight = np.zeros(len(points)), np.zeros(len(points))
    if view.scale <= 0:
        return Evidence(shift, weight)
    q = image.patient_to_index(points)
    pitch = np.asarray(image.spacing)
    local = normal @ image.direction
    projection = np.linalg.norm(local[:, :2], axis=1)
    k = np.rint(q[:, 2])
    dz = (k - q[:, 2]) * pitch[2]
    use = np.flatnonzero(
        (np.abs(dz) <= view.thickness * 0.5)
        & (projection >= 0.68)
        & (k >= 0)
        & (k < image.shape[2])
    )
    for start in range(0, len(use), 2048):
        ids = use[start : start + 2048]
        n = local[ids]
        p = projection[ids]
        along = n[:, :2] / p[:, None]
        across = along[:, ::-1] * [-1, 1]
        # n · (x - vertex) = s in physical coordinates.
        distance = (SAMPLES - (dz[ids] * n[:, 2])[:, None]) / p[:, None]
        rays = distance[:, None, :, None] * along[:, None, None, :]
        offsets = np.linspace(-2.6, 2.6, 9) if wide else np.array([-0.65, 0, 0.65])
        parallel = offsets[None, :, None, None] * across[:, None, None]
        xy = q[ids, None, None, :2] + (rays + parallel) / pitch[:2]
        ok = ((xy >= 0) & (xy <= np.array(image.shape[:2]) - 1)).all(axis=(1, 2, 3))
        if not ok.any():
            continue
        x, y = np.moveaxis(xy[ok], -1, 0)
        ids = ids[ok]
        coords = np.stack([x, y, np.broadcast_to(k[ids, None, None], x.shape)])
        profiles = map_coordinates(image.data, coords, order=1, output=float, prefilter=False)
        # Gaussian approximation to in-plane PSF + linear interpolation and slice profile.
        widths = np.array([0.70 * pitch[0], 0.70 * pitch[1], view.thickness / 2.355])
        sigma = np.maximum(0.32, np.linalg.norm(n[ok] * widths, axis=1))
        fit = matcher(profiles, sigma, view.scale, view.noise, wide=wide)
        if (
            fit.shift.shape != ids.shape
            or fit.weight.shape != ids.shape
            or not np.isfinite(fit.shift).all()
            or not np.isfinite(fit.weight).all()
            or np.any((fit.weight < 0) | (fit.weight > 1))
        ):
            raise ValueError("Invalid intensity votes")
        shift[ids] = fit.shift
        weight[ids] = fit.weight * p[ok] ** 2 * (1 - 0.6 * (dz[ids] / view.thickness) ** 2)
    return Evidence(shift, weight)


def agree(votes):
    """Two usable acquisitions required. A contradictory third vetoes a move."""
    w = np.stack([v.weight for v in votes])
    d = np.stack([v.shift for v in votes])
    active = w > 0
    width = np.where(active, d, -np.inf).max(0) - np.where(active, d, np.inf).min(0)
    supported = (active.sum(0) >= 2) & (width <= 0.60 + 1e-9)
    target = (d * w).sum(0) / np.maximum(w.sum(0), 1e-12)
    return Evidence(np.where(supported, target, 0), np.where(supported, w.sum(0), 0))


def graph(mesh):
    a, b = mesh.triangles.ravel(), np.roll(mesh.triangles, 1, axis=1).ravel()
    lengths = np.linalg.norm(mesh.points[a] - mesh.points[b], axis=1)
    w = 1 / np.maximum(lengths, 0.45) ** 2
    edges = csr_matrix((w, (a, b)), shape=(len(mesh.points),) * 2)
    return (edges + edges.T) * 0.5


def solve(edges, evidence, allowed):
    """Quadratic membrane + bending energy on scalar offsets, with fixed boundaries."""
    free = np.flatnonzero(allowed & (evidence.weight > 0))
    result = np.zeros(len(allowed))
    if not len(free):
        return result
    lap = laplacian(edges).tocsr()
    # Unknowns are zero off the free set, including in the bending term.
    columns = lap[:, free]
    w = evidence.weight[free]
    system = diags(w + 0.12) + 0.17 * columns[free] + 0.023 * (columns.T @ columns)
    x, code = cg(system, w * evidence.shift[free], rtol=1e-9, atol=1e-12, maxiter=400)
    if code or not np.isfinite(x).all():
        raise ValueError("Shell solver did not converge")
    result[free] = np.clip(x, -BOUND + 0.001, BOUND - 0.001)
    return result


def frame(mesh: TriangleMesh):
    edges = graph(mesh)
    normal = mesh.point_normals()
    normal = normal + (edges @ normal) / np.asarray(edges.sum(axis=1))
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    return edges, normal


def observations(mesh, normal, views, protected, matcher, pool=True):
    votes = [observe(view, mesh.points, normal, matcher=matcher) for view in views]
    if pool:
        for view, vote in zip(views, votes, strict=True):
            weak = np.flatnonzero((vote.weight == 0) & ~protected)
            if len(weak):
                wide = observe(view, mesh.points[weak], normal[weak], wide=True, matcher=matcher)
                vote.shift[weak] = wide.shift
                vote.weight[weak] = wide.weight
    return votes


def displacement(edges, normal, protected, votes, solver):
    evidence = agree(votes)
    allowed = (~protected) & (evidence.weight > 0)
    scalar = solver(edges, evidence, allowed)
    if (
        scalar.shape != allowed.shape
        or not np.isfinite(scalar).all()
        or scalar[~allowed].any()
        or (np.abs(scalar) > BOUND).any()
    ):
        raise ValueError("Invalid displacement")
    return scalar[:, None] * normal, allowed


def refine(mesh: TriangleMesh, views, protected, *, pool=True, matcher=match, solver=solve):
    edges, normal = frame(mesh)
    votes = observations(mesh, normal, views, protected, matcher, pool)
    motion, allowed = displacement(edges, normal, protected, votes, solver)
    return motion, allowed, votes


def trim(mesh, motion, allowed, strength=0.5):
    """Optional bounded finish. Only attenuate isolated displacement, never add one."""
    if not 0 <= strength <= 1 or np.any(motion[~allowed]):
        raise ValueError("Invalid attenuation or unfixed boundary")
    edges = graph(mesh)
    mean = (edges @ motion) / np.asarray(edges.sum(axis=1))
    length = np.linalg.norm(motion, axis=1)
    projected = np.einsum("ij,ij->i", mean, motion) / np.maximum(length, 1e-12)
    cut = np.clip(strength * (length - projected), 0, 0.12)
    return motion * (1 - np.minimum(1, cut / np.maximum(length, 1e-12)))[:, None]


def preserve_faces(mesh, motion):
    """Backtrack only on faces at risk. A separate intersection check is still required."""
    old = mesh.area_vectors()
    length2 = np.einsum("ij,ij->i", old, old)
    delta = motion.copy()
    for _ in range(30):
        new = TriangleMesh(mesh.points + delta, mesh.triangles).area_vectors()
        bad = (np.einsum("ij,ij->i", old, new) < 0.35 * length2) | (
            np.einsum("ij,ij->i", new, new) > 5 * length2
        )
        if not bad.any():
            return delta
        delta[np.unique(mesh.triangles[bad])] *= 0.5
    raise ValueError("Could not preserve triangle orientation and area")
