"""Fractional coverage of one closed LPS mesh on the physical planes of an MR stack.

Only the acquisition geometry is used. This predicts geometric occupancy, which
does not specify an MR signal. See forward.md for the profile assumptions.
"""

from __future__ import annotations

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.special import ndtr

from trasluz.core.volume import Volume
from trasluz.mesh.surface import TriangleMesh, mesh_stats


def _crossings(points, faces, shape, oversample):
    """Intersect parallel subpixel rays and triangles, retaining signed crossings."""
    # Reuse the shared voxeliser's edge convention but keep continuous ray depth.
    p = points.copy()
    p[:, :2] = (p[:, :2] + 0.5) * oversample - 0.5 - [1.234e-6, 2.718e-6]
    xy = p[faces, :2]
    lo = np.maximum(np.ceil(xy.min(axis=1)), 0).astype(int)
    hi = np.minimum(np.floor(xy.max(axis=1)), shape * oversample - 1).astype(int)
    spans = np.maximum(hi - lo + 1, 0)
    ends = np.cumsum(spans[:, 0] * spans[:, 1])
    # Bound temporary storage even if one triangle covers an entire image.
    for start in range(0, int(ends[-1]), 200_000):
        ray = np.arange(start, min(start + 200_000, ends[-1]))
        idx = np.searchsorted(ends, ray, side="right")
        offset = ray - ends[idx] + spans[idx, 0] * spans[idx, 1]
        i = lo[idx, 0] + offset // spans[idx, 1]
        j = lo[idx, 1] + offset % spans[idx, 1]
        tri = faces[idx]
        area = np.empty((len(tri), 3))
        for corner in range(3):
            # Evaluate a shared edge in the same order for both incident faces.
            a, b = tri[:, (corner + 1) % 3], tri[:, (corner + 2) % 3]
            u, v = np.minimum(a, b), np.maximum(a, b)
            ax, ay = p[u, 0], p[u, 1]
            cross = (p[v, 0] - ax) * (j - ay) - (p[v, 1] - ay) * (i - ax)
            cross[cross == 0] = np.finfo(float).tiny
            area[:, corner] = np.where(a < b, cross, -cross)
        enter = (area < 0).all(1)
        use = enter | (area > 0).all(1)
        if not use.any():
            continue
        w = area[use]
        depth = np.einsum("ij,ij->i", w, p[tri[use], 2]) / w.sum(axis=1)
        pixel = (i[use] // oversample) * shape[1] + (j[use] // oversample)
        yield pixel, depth, np.where(enter[use], 1.0, -1.0)


def project(
    mesh: TriangleMesh,
    image: Volume,
    matrix: np.ndarray,
    thickness_mm: float,
    *,
    profile: str = "box",
    sigma_mm: float = 0.35,
    oversample: int = 1,
) -> np.ndarray:
    """Return float32 coverage [i,j,k] in [0,1] for each acquired plane k.

    matrix maps mesh LPS mm to image LPS mm. The last image axis must be
    the slice axis. thickness_mm gives a rectangular width or Gaussian FWHM
    along the slice normal. A zero-width box selects the centre plane.
    sigma_mm is additional in-plane Gaussian blur. oversample is the number
    of midpoint samples along each in-plane pixel axis. Depth is integrated
    analytically between intersections. No image intensities are sampled.
    """
    if profile not in ("box", "gaussian"):
        raise ValueError("Expected a box or gaussian slice profile")
    if (
        not np.isfinite(thickness_mm)
        or thickness_mm < 0
        or (profile == "gaussian" and thickness_mm == 0)
    ):
        raise ValueError("Invalid slice thickness")
    if not np.isfinite(sigma_mm) or sigma_mm < 0:
        raise ValueError("Invalid in-plane blur")
    if (
        isinstance(oversample, bool)
        or not isinstance(oversample, (int, np.integer))
        or oversample < 1
    ):
        raise ValueError("Expected a positive integer oversampling factor")
    matrix = np.asarray(matrix, dtype=float)
    rot = matrix[:3, :3] if matrix.shape == (4, 4) else None
    if (
        rot is None
        or not np.isfinite(matrix).all()
        or not np.allclose(matrix[3], [0, 0, 0, 1])
        or not np.allclose(rot.T @ rot, np.eye(3), atol=1e-6)
        or np.linalg.det(rot) < 0
    ):
        raise ValueError("Expected a rigid registration without reflection")
    if not np.allclose(image.direction.T @ image.direction, np.eye(3), atol=1e-5):
        raise ValueError("Expected orthogonal image axes")
    info = mesh_stats(mesh)
    if not info.watertight or not info.signed_volume_mm3:
        raise ValueError("A closed oriented surface enclosing a volume is required")
    points = image.patient_to_index(mesh.points @ rot.T + matrix[:3, 3])
    spacing = np.asarray(image.spacing)
    width = thickness_mm / spacing[2]
    sigma = sigma_mm / spacing[:2]
    size = np.asarray(image.shape[:2])
    # Rasterise outside the field of view too, where blurring can reach the image.
    halo = np.floor(4 * sigma + 0.5).astype(int)
    lower = np.maximum(np.floor(points[:, :2].min(0)).astype(int) - halo, -halo)
    upper = np.minimum(np.ceil(points[:, :2].max(0)).astype(int) + halo + 1, size + halo)
    shape = upper - lower
    result = np.zeros(image.shape, dtype=np.float32)
    if (shape <= 0).any() or (lower >= size).any() or (upper <= 0).any():
        return result
    points[:, :2] -= lower
    batches = list(_crossings(points, mesh.triangles, shape, oversample))
    if not batches:
        return result
    pixel, z, sign = map(np.concatenate, zip(*batches, strict=True))
    del batches
    sign *= np.sign(image.determinant * info.signed_volume_mm3) / oversample**2
    # Each entry adds a cumulative profile and each exit subtracts one.
    # A slab can include multiple intervals of the same structure on one ray.
    zmin, zmax = z.min(), z.max()
    start, stop = np.maximum(0, lower), np.minimum(size, upper)
    target = tuple(map(slice, start, stop))
    local = tuple(map(slice, start - lower, stop - lower))
    for k in range(image.shape[2]):
        if profile == "gaussian":
            weight = ndtr((k - z) * np.sqrt(8 * np.log(2)) / width)
        elif k < zmin - width / 2 - 1e-10 or k > zmax + width / 2 + 1e-10:
            continue
        elif width == 0:
            # A plane coincident with a facet owns the interval [entry, exit).
            # Roundoff from barycentric interpolation must not split that face.
            weight = z <= k + 1e-10
        else:
            weight = np.clip((k - z) / width + 0.5, 0, 1)
        plane = np.bincount(pixel, sign * weight, minlength=int(shape.prod())).reshape(shape)
        if sigma_mm:
            plane = gaussian_filter(plane, sigma, mode="constant")
        result[(*target, k)] = plane[local].clip(0, 1)
    return result
