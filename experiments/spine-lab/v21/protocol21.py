"""Synthetic sparse sections and a dense image. Candidates receive observations only."""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy import ndimage as ndi

from trasluz.core.volume import Volume
from trasluz.prepare import interpolate_labels

SIZE = (75, 65, 95)
PLANES = slice(2, None, 5)
GROUPS = (
    (1, 2, 3, 4),
    (5, 6, 7),
    (8, 9, 10, 11, 12, 13),
    (14, 15, 16, 17, 18, 19),
    (20, 21, 22, 23),
    (24, 25),
    (26, 27),
)
NAMES = ("bone", "disc", "cartilage", "nerve", "tendon", "muscle", "organ")
KEYS = sum(GROUPS, ())
SCENARIOS = ("clean", "weak", "artifact", "absent", "partial")
HIDDEN = np.ones(SIZE, dtype=bool)
HIDDEN[PLANES] = False
HIDDEN[:, :, PLANES] = False
HIDDEN.flags.writeable = False


@dataclass(frozen=True)
class Observations:
    known: np.ndarray
    fixed: np.ndarray
    zfill: np.ndarray
    xfill: np.ndarray | None
    image: np.ndarray
    keys: tuple[int, ...]


def _fill(sparse, axis):
    affine = np.eye(4)
    affine[axis, axis] = PLANES.step
    affine[axis, 3] = PLANES.start
    grid = interpolate_labels(Volume(sparse, affine), target_spacing_mm=1.0).volume
    if grid.shape != SIZE or not np.allclose(grid.affine, np.eye(4)):
        raise ValueError("Unexpected grid")
    if not np.array_equal(np.moveaxis(grid.data, axis, 0)[PLANES], np.moveaxis(sparse, axis, 0)):
        raise ValueError("Changed a fixed plane")
    grid.data.flags.writeable = False
    return grid.data


@lru_cache(maxsize=2)
def solids(seed):
    """Four staggered blocks, three separate sandwiches and curved tube pairs."""
    rng = np.random.default_rng(seed)
    x, y, z = np.ogrid[: SIZE[0], : SIZE[1], : SIZE[2]]
    truth = np.zeros(SIZE, dtype=np.uint8)
    phase = rng.uniform(-np.pi, np.pi)
    centre = 37 + rng.uniform(-0.8, 0.8) + 1.45 * np.sin(z / 18 + phase)
    depth = 28 + rng.uniform(-0.8, 0.8) + 1.5 * np.cos(z / 17 + phase)
    u = x - centre
    v = y - depth
    h = (
        z
        + rng.uniform(-0.075, 0.075) * u
        + rng.uniform(-0.07, 0.07) * v
        + 0.24 * np.sin(u / 7 + phase)
    )
    for key, mid in zip(GROUPS[0], (17, 37, 57, 77), strict=True):
        dz = h - mid
        rx, ry = rng.uniform(11.5, 12.8), rng.uniform(8.1, 9.2)
        waist = 1 - 0.065 * np.exp(-((dz / 3) ** 2))
        body = (abs(u) / (rx * waist)) ** 2.6 + (abs(v) / (ry * waist)) ** 2.6 + (
            abs(dz) / 5.55
        ) ** 14 <= 1
        stub = ((abs(u) - 10.5) / 6.8) ** 2 + ((v - 4.2) / 3.5) ** 2 + (
            (dz + 0.085 * abs(u)) / 3.35
        ) ** 2 <= 1
        truth[body | stub] = key
    for i, mid in enumerate((27, 47, 67)):
        dz = h - mid
        radius = (u / rng.uniform(9.6, 10.9)) ** 2 + (v / rng.uniform(6.7, 7.8)) ** 2
        disc = (radius <= 1) & (abs(dz) <= 2.48 - 0.18 * radius)
        truth[disc] = 5 + i
        plate = (radius <= 0.88) & (abs(dz) <= 4.5) & ~disc
        truth[plate & (dz < 0)] = 8 + i * 2
        truth[plate & (dz > 0)] = 9 + i * 2
    for i, sign in enumerate((-1, 1)):
        bend = rng.uniform(-np.pi, np.pi)

        def tube(key, a, b, start, end, radius):
            dist = (x - a) ** 2 + (y - b) ** 2 + np.maximum(np.maximum(start - z, z - end), 0) ** 2
            truth[dist <= radius**2] = key

        tube(
            14 + i,
            centre + sign * (4.4 + 1.15 * np.sin(z / 8 + bend)),
            depth + 13.0 + np.cos(z / 10 + bend),
            8,
            86,
            rng.uniform(1.7, 2.1),
        )
        for j, mid in enumerate((27, 67)):
            t = np.clip((z - mid + 10) / 20, 0, 1)
            tube(
                16 + 2 * j + i,
                centre + sign * (8.4 + 5 * t),
                depth + 11 + 2 * np.sin(t * 2.8 + phase / 3),
                mid - 10,
                mid + 10,
                rng.uniform(1.4, 1.73),
            )
            tube(
                20 + 2 * j + i,
                centre + sign * (11 + 4 * t),
                depth + 23.2 + 1.8 * np.cos(t * 3.7 + bend),
                mid - 14,
                mid + 14,
                rng.uniform(1.55, 2.0),
            )
        a = u - sign * (22.8 + np.sin(z / 14 + bend))
        b = v - 16.8 - 0.035 * (z - 47)
        muscle = (a / rng.uniform(6.0, 6.7)) ** 2 + ((b + sign * 0.2 * a) / 8.6) ** 2 + (
            (z - 47) / 41
        ) ** 4 <= 1
        truth[muscle & (truth == 0)] = 24 + i
        dz = z - rng.uniform(37, 57)
        a = u - sign * (21.3 + 0.012 * dz**2)
        b = v + 11.8 + sign * 0.16 * dz
        organ = (a / 7.2) ** 2 + (b / 8.3) ** 2 + (dz / rng.uniform(14, 19)) ** 2 <= 1
        truth[organ & (truth == 0)] = 26 + i
    # Each synthetic instance represents a single solid. Remove rasterisation
    # specks at generation time, before deriving any inputs or testing methods.
    for key in KEYS:
        components, count = ndi.label(truth == key)
        if not count:
            raise ValueError("Empty synthetic solid")
        if count > 1:
            body = np.argmax(np.bincount(components.ravel())[1:]) + 1
            truth[(components != 0) & (components != body)] = 0
    truth.flags.writeable = False
    return truth


@lru_cache(maxsize=3)
def _observed(seed, partial, single):
    truth = solids(seed).copy()
    if partial:
        # Omit one cap, one short path, one tendon and one organ. Do not
        # silently replace them with their neighbours or the opposite instance.
        truth[np.isin(truth, (10, 17, 22, 27))] = 0
    fixed = np.zeros(SIZE, bool)
    fixed[:, :, PLANES] = True
    if not single:
        fixed[PLANES] = True
    known = np.where(fixed, truth, 0)
    zfill = _fill(known[:, :, PLANES].copy(), 2)
    xfill = None if single else _fill(known[PLANES].copy(), 0)
    for a in (known, fixed, truth):
        a.flags.writeable = False
    return truth, known, fixed, zfill, xfill


def challenge(seed, scenario):
    if scenario not in SCENARIOS:
        raise ValueError(scenario)
    truth, known, fixed, zfill, xfill = _observed(seed, scenario == "partial", scenario == "absent")
    rng = np.random.default_rng([seed, 21])
    levels = np.repeat(
        rng.permutation([55.0, 76.0, 97.0, 118.0, 139.0, 160.0, 181.0]), list(map(len, GROUPS))
    )
    if scenario == "weak":
        levels = 112 + 0.06 * (levels - 112)
    intensity = np.r_[18.0, levels + rng.uniform(-3, 3, len(levels))].astype(np.float32)
    image = ndi.gaussian_filter(intensity[truth], 0.72)
    image += rng.normal(0, 7, SIZE).astype(np.float32)
    if scenario == "artifact":
        image[13:61, 12:56, 34:65] = image[14:62, 12:56, 36:67].copy()
    image.flags.writeable = False
    keys = tuple(int(k) for k in np.unique(known) if k)
    return Observations(known, fixed, zfill, xfill, image, keys), truth


def development(seed, scenario="clean"):
    if seed not in (17, 101, 202):
        raise ValueError("Development seeds only")
    return challenge(seed, scenario)[0]
