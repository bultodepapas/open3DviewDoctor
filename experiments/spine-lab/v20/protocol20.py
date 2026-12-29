"""Five groups of synthetic objects, two sparse label stacks and one noisy dense image."""

from __future__ import annotations

from functools import lru_cache

import numpy as np
from scipy import ndimage as ndi

from trasluz.core.volume import Volume
from trasluz.prepare import interpolate_labels

SIZE = (75, 65, 75)
PLANES = slice(2, None, 5)
GROUPS = ((1, 2, 3), (4, 5), (6, 7), (8, 9), (10, 11))
NAMES = ("bones", "discs", "nerves", "muscles", "organs")
SCENARIOS = ("clean", "weak", "absent", "artifact", "no_organs")
HIDDEN = np.ones(SIZE, dtype=bool)
HIDDEN[PLANES] = False
HIDDEN[:, :, PLANES] = False
HIDDEN.flags.writeable = False


def _fill(sparse, axis):
    affine = np.eye(4)
    affine[axis, axis] = PLANES.step
    affine[axis, 3] = PLANES.start
    volume = interpolate_labels(Volume(sparse, affine), target_spacing_mm=1.0).volume
    if volume.shape != SIZE or not np.allclose(volume.affine, np.eye(4)):
        raise ValueError("Unexpected synthetic grid")
    if not np.array_equal(np.moveaxis(volume.data, axis, 0)[PLANES], np.moveaxis(sparse, axis, 0)):
        raise ValueError("Changed a native observation")
    volume.data.flags.writeable = False
    return volume.data


def fill_cross(cross):
    return _fill(cross, 0)


@lru_cache(maxsize=2)
def solids(seed):
    """Illustrative geometric analogues. No patient or atlas input."""
    rng = np.random.default_rng(seed)
    x, y, z = np.ogrid[: SIZE[0], : SIZE[1], : SIZE[2]]
    truth = np.zeros(SIZE, dtype=np.uint8)
    phase = rng.uniform(-np.pi, np.pi)
    centre = 37 + rng.uniform(-1, 1) + 1.6 * np.sin(z / 18 + phase)
    depth = 29 + rng.uniform(-1, 1) + 1.5 * np.cos(z / 17 + phase)
    u = x - centre
    v = y - depth
    h = z + rng.uniform(-0.055, 0.055) * u + rng.uniform(-0.06, 0.06) * v
    # Three gently waisted superellipsoids, with paired projecting stubs.
    for label, mid in enumerate((17, 37, 57), 1):
        dz = h - mid
        rx, ry = rng.uniform(11.8, 13.4), rng.uniform(8.2, 9.5)
        waist = 1 - 0.065 * np.exp(-((dz / 4) ** 2))
        body = (abs(u) / (rx * waist)) ** 2.6 + (abs(v) / (ry * waist)) ** 2.6 + (
            abs(dz) / 8.15
        ) ** 8 <= 1
        stub = ((abs(u) - 11) / 6.5) ** 2 + ((v - 5) / 3.6) ** 2 + (
            (dz + 0.13 * abs(u)) / 3.75
        ) ** 2 <= 1
        truth[body | stub] = label
    for label, mid in ((4, 27), (5, 47)):
        radius = (u / rng.uniform(10, 11.5)) ** 2 + (v / rng.uniform(7.0, 8.2)) ** 2
        disc = (radius <= 1) & (abs(h - mid) <= 2.65 - 0.45 * radius)
        truth[disc & (truth == 0)] = label
    for i, sign in enumerate((-1, 1)):
        # Curved thin tubes, long tapering volumes and offset rounded solids.
        bend = rng.uniform(0, 2 * np.pi)
        path_x = centre + sign * (4.6 + 1.65 * np.sin(z / 7 + bend) + 0.17 * np.maximum(z - 49, 0))
        path_y = depth + 14.0 + 1.6 * np.cos(z / 9 + bend)
        r = rng.uniform(1.65, 2.15) + 0.15 * np.sin(z / 4 + bend)
        path = (x - path_x) ** 2 + (y - path_y) ** 2 + np.maximum(abs(z - 37) - 29, 0) ** 2 <= r**2
        truth[path] = 6 + i
        a = u - sign * (19.7 + 1.65 * np.sin(z / 14 + bend))
        b = v - 17.5 - 0.07 * (z - 37)
        muscle = (a / rng.uniform(6, 7.7)) ** 2 + ((b + sign * 0.28 * a) / 8.5) ** 2 + (
            (z - 37) / 32
        ) ** 4 <= 1
        truth[muscle & (truth == 0)] = 8 + i
        dz = z - rng.uniform(30, 44)
        a = u - sign * (21.5 + 0.012 * dz**2)
        b = v + 12 + sign * 0.16 * dz
        organ = (a / 7.7) ** 2 + (b / 8.7) ** 2 + (dz / rng.uniform(12, 16)) ** 2 <= 1
        truth[organ & (truth == 0)] = 10 + i
    truth.flags.writeable = False
    return truth


@lru_cache(maxsize=4)
def _inputs(seed, no_organs):
    truth = solids(seed).copy()
    if no_organs:
        truth[truth >= 10] = 0
    primary = truth[:, :, PLANES].copy()
    cross = truth[PLANES].copy()
    for data in (truth, primary, cross):
        data.flags.writeable = False
    return truth, primary, cross, _fill(primary, 2)


def challenge(seed, scenario):
    if scenario not in SCENARIOS:
        raise ValueError(scenario)
    truth, primary, cross, base = _inputs(seed, scenario == "no_organs")
    rng = np.random.default_rng([seed, 20])
    levels = np.repeat(rng.permutation([58.0, 86.0, 114.0, 142.0, 170.0]), list(map(len, GROUPS)))
    if scenario == "weak":
        levels = 104 + (levels - 104) * 0.055
    intensities = np.r_[18.0, levels + rng.uniform(-3, 3, len(levels))].astype(np.float32)
    image = ndi.gaussian_filter(intensities[truth], 0.72)
    image += rng.normal(0, 7, SIZE).astype(np.float32)
    if scenario == "artifact":
        # A signal-only offset, never wrap data across faces.
        image[15:60, 12:55, 24:51] = image[16:61, 12:55, 26:53].copy()
    if scenario == "absent":
        cross = None
    image.flags.writeable = False
    return (primary, cross, image, base), truth


def development(seed, scenario="clean"):
    if seed not in (17, 101, 202):
        raise ValueError("Use the development shapes only")
    return challenge(seed, scenario)[0]
