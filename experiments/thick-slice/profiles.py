"""Where do the public masks put an outline, compared with the edge in their own image?

For points on a mask's surface: the image along the normal, and how far the steepest place within
1.5 mm lies from the mask's surface. If the masks themselves are half a millimetre off the edge,
no measurement against them can show an improvement smaller than that.
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage

from trasluz.core.volume import Volume

STEPS = np.arange(-3, 3.01, 0.1)


def profiles(image: Volume, mask: np.ndarray, n: int = 4000, seed: int = 0):
    at = np.argwhere(mask)
    lo = np.maximum(at.min(0) - 12, 0)
    hi = np.minimum(at.max(0) + 13, mask.shape)
    box = tuple(slice(a, b) for a, b in zip(lo, hi))
    m, img = mask[box], image.data[box].astype(np.float32)
    s = np.array(image.spacing)
    d = ndimage.distance_transform_edt(m, sampling=s) - ndimage.distance_transform_edt(~m, sampling=s)
    d = ndimage.gaussian_filter(d.astype(np.float32), 1.0 / s)
    g = np.stack(np.gradient(d, *s), -1)
    near = np.argwhere(np.abs(d) < s.max() / 2)
    near = near[np.all((near > 4) & (near < np.array(m.shape) - 5), axis=1)]
    pick = near[np.random.default_rng(seed).permutation(len(near))[:n]]
    normal = -g[tuple(pick.T)]
    size = np.linalg.norm(normal, axis=1)
    normal = normal / np.maximum(size, 1e-6)[:, None]
    start = pick * s + normal * d[tuple(pick.T)][:, None]
    line = start[:, None] + normal[:, None] * STEPS[None, :, None]
    values = ndimage.map_coordinates(img, (line / s).reshape(-1, 3).T, order=1, mode="nearest")
    return values.reshape(len(pick), -1)


def offsets(values: np.ndarray, reach: float = 1.5):
    """Of the steepest place, in mm outwards from the mask, and which way the image goes there."""
    slope = np.gradient(ndimage.gaussian_filter1d(values, 3, axis=1), 0.1, axis=1)
    inside = np.abs(STEPS) <= reach
    k = np.abs(slope[:, inside]).argmax(1)
    return STEPS[inside][k], np.sign(slope[:, inside][np.arange(len(k)), k])


def tell(name: str, image: Volume, mask: np.ndarray) -> None:
    v = profiles(image, mask)
    at, sign = offsets(v)
    q = np.percentile(at, [10, 25, 50, 75, 90])
    mean = v.mean(0) / np.percentile(image.data, 99)
    print(f"{name:26s} edge at {np.round(q, 2)} mm, darker outside {np.mean(sign < 0):.2f}, |edge| mean {np.abs(at).mean():.2f}, profile {np.round(mean[::6], 2)}", flush=True)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    from trasluz.core.volume import load_nifti

    root = Path(sys.argv[1])
    for case in sys.argv[2:]:
        image, truth = load_nifti(root / case / "thin.nii.gz"), load_nifti(root / case / "truth.nii.gz")
        for v in (3, 4, 203, 204, 100):
            tell(f"{case} {v}", image, truth.data == v)
