"""Held-out variations. Modify synthetic truth before generating any observations."""

import numpy as np
from protocol22 import DISCS, GROUPS, PLANES, SIZE

# isort: split
from protocol21 import SCENARIOS, Observations, _fill, challenge, solids
from scipy import ndimage as ndi

SEEDS = tuple(range(2200, 2208))
CONDITIONS = (*SCENARIOS, "irregular", "missing_disc", "offset")


def signal(seed, truth):
    """Replay the V21 clean signal generator, with the original noise draw."""
    rng = np.random.default_rng([seed, 21])
    levels = np.repeat(rng.permutation(np.arange(55.0, 182, 21)), list(map(len, GROUPS)))
    intensity = np.r_[18.0, levels + rng.uniform(-3, 3, len(levels))].astype(np.float32)
    image = ndi.gaussian_filter(intensity[truth], 0.72)
    image += rng.normal(0, 7, SIZE).astype(np.float32)
    image.flags.writeable = False
    return image


def trial(seed, name):
    if name in SCENARIOS:
        return challenge(seed, name)
    truth = solids(seed).copy()
    key = DISCS[seed % len(DISCS)]
    if name == "missing_disc":
        truth[truth == key] = 0
    elif name == "irregular":
        # Carve a single asymmetric scallop into a rim, leaving both caps intact.
        x, y, _ = np.nonzero(truth == key)
        X, Y = np.ogrid[: SIZE[0], : SIZE[1]]
        cut = (X - x.max()) ** 2 + (Y - np.median(y) - (seed % 5 - 2)) ** 2 <= 3.5**2
        truth[cut[..., None] & (truth == key)] = 0
        if ndi.label(truth == key)[1] != 1:
            raise ValueError("Broken synthetic disc")
    elif name == "offset":
        # Keep the same sampling lattice but move the entire stack off-centre.
        if truth[:, :, -2:].any():
            raise ValueError("Translation would truncate the phantom")
        truth = np.roll(truth, 2, axis=2)
    else:
        raise ValueError(name)
    fixed = np.zeros(SIZE, bool)
    fixed[PLANES] = True
    fixed[:, :, PLANES] = True
    known = np.where(fixed, truth, 0)
    zfill = _fill(known[:, :, PLANES].copy(), 2)
    xfill = _fill(known[PLANES].copy(), 0)
    keys = tuple(int(k) for k in np.unique(known) if k)
    for a in (known, fixed, truth):
        a.flags.writeable = False
    return Observations(known, fixed, zfill, xfill, signal(seed, truth), keys), truth
