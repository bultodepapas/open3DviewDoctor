"""Three finite-step scalar reconstructions with a common slab fidelity term.

The block and wavelet passes operate in voxel units. The cosine prior uses
physical pitch. Thresholds are heuristics for normalized synthetic intensities.
"""

import numpy as np
from scipy.fft import dctn, idctn
from scipy.ndimage import convolve1d


def _iterate(p, prior):
    """Fit a correction z through x = pilot + w*z.

    Changes in flat regions need stronger evidence. The nonzero floor still
    allows a correction there. Since w <= 1, the original curvature bound
    applies to the transformed loss, whose gradient is w * grad D(x).
    """
    energy = sum(g * g for g in np.gradient(p.pilot))
    w = 0.05 + 0.95 * energy / (energy + (0.06 + 3 * float(p.sigma)) ** 2)
    step = 0.6 / float(p.bound)
    z = np.zeros_like(p.pilot)
    for i in range(6):
        trial = z - step * w * p.gradient(p.pilot + w * z)
        z = prior(trial, i)
    return np.clip(p.pilot + w * z, -0.08, 1.08)


def _svt(matrices, threshold):
    """Nuclear norm proximal map on column-centred patch matrices."""
    mean = matrices.mean(axis=-2, keepdims=True)
    u, s, vh = np.linalg.svd(matrices - mean, full_matrices=False)
    return mean + (u * np.maximum(0, s - threshold)[..., None, :]) @ vh


def _blocks(x, i, threshold):
    # Cycle the unfolding direction and offset the partition to limit seams.
    # Symmetric padding keeps opposite faces of the volume independent.
    a = np.moveaxis(x, i % 3, 0)
    offset = (i % 4, (i + 1) % 4, (2 * i) % 4)
    pad = [(o, -(o + n) % 4) for n, o in zip(a.shape, offset)]
    image = np.pad(a, pad, mode="symmetric")
    d, w, h = image.shape
    tiles = image.reshape(d // 4, 4, w // 4, 4, h // 4, 4).transpose(0, 2, 4, 1, 3, 5)
    shrunk = _svt(tiles.reshape(-1, 4, 16), threshold)
    image = shrunk.reshape(tiles.shape).transpose(0, 3, 1, 4, 2, 5).reshape(image.shape)
    crop = tuple(slice(o, o + n) for n, o in zip(a.shape, offset))
    return np.moveaxis(image[crop], 0, i % 3)


def rank(p):
    """Alternate data steps and local singular value shrinkage on 4³ blocks."""
    return _iterate(p, lambda x, i: _blocks(x, i, 0.65 * float(p.sigma)))


_SPLINE = np.array([1, 4, 6, 4, 1]) / 16
_DILATED = np.zeros(9)
_DILATED[::2] = _SPLINE


def _starlet(x, sigma):
    """Two undecimated cubic B-spline scales with firm detail shrinkage.

    Each noise gain is the L2 norm of the corresponding 3D detail impulse
    response on an infinite grid. After slab inversion the noise can be
    correlated, so these gains only set relative scales.
    """
    out = np.zeros_like(x)
    for kernel, gain in ((_SPLINE, 0.95654), (_DILATED, 0.12034)):
        low = x
        for axis in range(3):
            low = convolve1d(low, kernel, axis=axis, mode="reflect")
        detail = x - low
        magnitude = np.abs(detail)
        threshold = sigma * gain
        # Linear transition from zero at t to the identity at 4t.
        firm = np.minimum(magnitude, (4 / 3) * np.maximum(magnitude - threshold, 0))
        out += np.copysign(firm, detail)
        x = low
    return x + out


def wavelet(p):
    """Alternate data steps and thresholded starlet synthesis."""
    return _iterate(p, lambda x, _: _starlet(x, 0.25 * float(p.sigma)))


def _spectrum(shape, spacing):
    """Eigenvalues of the positive, cell-centred Neumann grid Laplacian."""
    lam = np.zeros(shape, dtype="f")
    for axis, (n, pitch) in enumerate(zip(shape, spacing)):
        k = np.arange(n)
        eigen = (2 * np.sin(np.pi * k / (2 * n)) / pitch) ** 2
        lam += np.expand_dims(eigen, tuple(j for j in range(3) if j != axis))
    return lam


def fractional(p):
    """Apply the quadratic resolvent (I + beta L^(3/2))^-1 after each step."""
    lam = _spectrum(p.pilot.shape, p.spacing)
    multiplier = 1 / (1 + 4 * float(p.sigma) * lam**1.5)

    def resolve(x, _):
        coefficients = dctn(x, type=2, norm="ortho")
        return idctn(coefficients * multiplier, type=2, norm="ortho")

    return _iterate(p, resolve)


MODELS = {"rank": rank, "wavelet": wavelet, "fractional": fractional}
