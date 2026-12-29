"""Synthetic paired V19 observations. Only the scorer receives dense truth and region."""

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v17"))
from protocol17 import PLANES, SIZE, Phantom, phantom

SEEDS = tuple(range(1904, 1920))
SCENARIOS = (
    "clean",
    "single",
    "patch",
    "real",
    "weak_false",
    "weak_real",
    "warp",
    "shift",
    "absent",
)


def _acquire(labels: np.ndarray, seed: int, weak: bool) -> np.ndarray:
    """Blur within each acquired XZ plane, using independent noise from the primary view."""
    means = [20, 120, 120, 120] if weak else [20, 120, 65, 145]
    image = ndi.gaussian_filter(np.asarray(means, dtype=np.float32)[labels], (0.6, 0, 0.6))
    rng = np.random.default_rng([seed, 19])
    image += rng.normal(0, 6, image.shape).astype(np.float32)
    return image


def _move(columns: np.ndarray, seed: int) -> None:
    """Move one directed internal transition two cells along Z in each target column."""
    lower = 1 + (seed // 2) % 2
    edges = (columns[..., :-1] == lower) & (columns[..., 1:] == lower + 1)
    x, y, z = np.nonzero(edges)
    if seed % 2:
        columns[x, y, z + 1] = lower
        columns[x, y, z + 2] = lower
    else:
        columns[x, y, z] = lower + 1
        columns[x, y, z - 1] = lower + 1


def challenge(seed: int, scenario: str) -> tuple[Phantom, np.ndarray | None, np.ndarray | None]:
    """Return a V17 case, secondary intensity and optional whole-Z scoring box."""
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario {scenario!r}")
    case = phantom(
        seed, missing=scenario == "absent", shift=int(scenario == "shift"), warp=scenario == "warp"
    )
    if case.cross is None:
        return case, None, None

    # For registration controls move the entire acquired signal, including noise.
    if scenario in ("clean", "shift", "warp"):
        image = _acquire(case.truth[:, PLANES], seed, False)
        if scenario == "shift":
            image = ndi.shift(image, (1, 0, 0), order=0, cval=20)
        if scenario == "warp":
            image[23:27, 4:7] = ndi.shift(image[23:27, 4:7], (0, 0, 3), order=0, cval=20)
            region = np.zeros(SIZE, dtype=bool)
            region[23:27, 20:35] = True
            return case, image, region
        return case, image, None

    # Cross the sign and interface with two central gaps and two pairs of sampled rows.
    x = 23 + 5 * ((seed // 4) % 2)
    row = 4 + (seed // 8) % 2
    y = PLANES.start + row * PLANES.step
    region = np.zeros(SIZE, dtype=bool)
    region[x : x + 4, y - 4 : y + 10] = True
    if scenario in ("real", "weak_real"):
        # Continue the same displacement through all four intervening hidden rows.
        truth = case.truth.copy()
        _move(truth[x : x + 4, y : y + 6], seed)
        case = replace(case, truth=truth, cross=truth[:, PLANES].copy())
    else:
        # Annotation errors affect labels alone. No hidden rows enter this operation.
        cross = case.cross.copy()
        if scenario == "single":
            _move(cross[x + 1 : x + 2, row : row + 1], seed)
        else:
            _move(cross[x : x + 4, row : row + 2], seed)
        case = replace(case, cross=cross)
    return case, _acquire(case.truth[:, PLANES], seed, scenario.startswith("weak_")), region
