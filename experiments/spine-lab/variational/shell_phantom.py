"""Synthetic border-fitting cases in world XYZ millimetres. No exam data or anatomy."""

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.special import ndtr

CONDITIONS = ("clean", "weak", "flat", "decoy", "offset")

# Shape, spacing, centre, signed contrast. The two sagittal slice grids are staggered.
_VIEWS = (
    ((13, 51, 49), (3.0, 0.65, 0.65), (0, 0, 0), 65.0),
    ((13, 49, 45), (2.8, 0.70, 0.70), (0.7, 0.2, -0.2), -58.0),
    ((47, 45, 11), (0.75, 0.75, 3.2), (0, 0, 0), 55.0),
)


def analytic_distance(seed: int, xyz: np.ndarray) -> np.ndarray:
    """Evaluate the negative-inside field at N × 3 points, independent of any grid.

    The rounded-box distance is exact in unbent coordinates. After the quadratic
    bend, its zero set defines the surface and its magnitude approximates distance.
    """
    rng = np.random.default_rng(seed)
    half_size = np.array([10, 8, 7]) + rng.uniform(-0.5, 0.5, 3)
    radius = 3.5
    local = np.array(xyz, dtype=float, copy=True)
    if local.ndim != 2 or local.shape[1] != 3:
        raise ValueError("Expected an N × 3 array of world coordinates")
    local[:, 1] -= 0.012 * local[:, 0] ** 2
    q = np.abs(local) - (half_size - radius)
    return np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(axis=1), 0) - radius


def _grid(shape, spacing, centre):
    affine = np.diag([*spacing, 1.0])
    affine[:3, 3] = centre - (np.array(shape) - 1) * spacing / 2
    xyz = np.indices(shape).reshape(3, -1).T * spacing + affine[:3, 3]
    return xyz, affine


def _acquire(seed, condition, view):
    shape, spacing, centre, contrast = _VIEWS[view]
    xyz, affine = _grid(shape, spacing, centre)
    if condition == "flat":
        return np.full(shape, 120, dtype=np.float32), affine
    if condition == "offset" and view == 2:
        # Move only the axial signal by three in-plane pixels. Keep its stated affine.
        xyz[:, 1] -= 2.25
    if condition == "weak":
        contrast *= 0.1

    # Midpoint quadrature over the slice thickness with a soft 0.25 mm transition.
    # The remaining point spread acts only in the acquired plane.
    axis = np.argmax(spacing)
    fraction = np.zeros(len(xyz))
    samples = 8
    for shift in (np.arange(samples) + 0.5) / samples - 0.5:
        distance = analytic_distance(seed, xyz + shift * affine[:3, axis])
        fraction += ndtr(-distance / 0.25)
        if condition == "decoy":
            # A stronger, opposite-polarity transition 2 mm outside the real border.
            fraction += 1.6 * ndtr((distance - 2) / 0.25)
    sigma = 0.5 / np.array(spacing)
    sigma[axis] = 0
    signal = gaussian_filter(fraction.reshape(shape) / samples, sigma)
    x, y, z = xyz.T
    bias = 1 + 0.08 * np.sin(x / 12 + y / 22 + view) + 0.04 * np.cos(z / 10)
    rng = np.random.default_rng([seed, view, 1])
    image = (120 + contrast * signal) * bias.reshape(shape) + rng.normal(0, 4, shape)
    return image.astype(np.float32), affine


def make_case(
    seed: int, condition: str
) -> tuple[np.ndarray, np.ndarray, list[tuple[np.ndarray, np.ndarray]], np.ndarray]:
    """Return perturbed labels, voxel-centre affine, three (image, affine) pairs and truth.

    The label and signed truth grids share a 1 mm lattice. Each seed fixes the
    shape, starting error and noise draws across all acquisition conditions.
    """
    if condition not in CONDITIONS:
        raise ValueError(f"Unknown phantom condition: {condition}")
    shape = (35, 33, 31)
    xyz, affine = _grid(shape, (1, 1, 1), (0, 0, 0))
    truth = analytic_distance(seed, xyz)
    x, y, z = xyz.T
    phase = np.random.default_rng([seed, 1]).uniform(0, 2 * np.pi)
    error = 0.72 * np.sin(y / 4 + phase) + 0.48 * np.sin((x + z) / 5 - phase)
    labels = (truth < error).reshape(shape).astype(np.uint8)
    views = [_acquire(seed, condition, i) for i in range(len(_VIEWS))]
    return labels, affine, views, truth.reshape(shape).astype(np.float32)
