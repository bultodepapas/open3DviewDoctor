"""Paired synthetic V18 challenges. Only the scorer receives truth and the local region."""

from dataclasses import replace

import numpy as np
from protocol17 import PLANES, SIZE, Phantom, phantom
from scipy import ndimage as ndi

# One shape per sign × amplitude × width combination. Reuse it across all scenarios.
SEEDS = (1800, 1801, 1802, 1803, 1804, 1805, 1806, 1807)
SCENARIOS = ("clean", "damage", "weak", "absent", "shift", "local_warp", "smooth_warp", "mixed")


def _displacement(seed: int) -> np.ndarray:
    """A tapered Z shift between two primary planes, defined without looking at labels."""
    rng = np.random.default_rng([seed, 18])
    anchors = np.arange(SIZE[0])[PLANES]
    start = rng.choice(anchors[3:7])
    centre = rng.integers(4, 7)
    sign = 1 if seed % 2 else -1
    amplitude = 2 + (seed // 2) % 2
    radius = 2 + (seed // 4) % 2

    # A raised cosine on each axis has zero slope at the ends. Round only once,
    # when sampling the label stack, to keep categorical values intact.
    x = np.clip((np.arange(SIZE[0]) - start) / PLANES.step, 0, 1)
    y = np.clip((np.arange(SIZE[1])[PLANES] - anchors[centre]) / (radius * PLANES.step), -1, 1)
    envelope = np.sin(np.pi * x[:, None]) ** 2 * np.cos(np.pi * y[None, :] / 2) ** 2
    return np.rint(sign * amplitude * envelope).astype(int)


def _region(shift: np.ndarray) -> np.ndarray:
    """Cover the local interpolation stencil, independent of label values or predictions."""
    footprint = np.zeros(SIZE[:2], dtype=bool)
    footprint[:, PLANES] = shift != 0
    # A clipped in-plane distance can reach one pitch plus a half-cell boundary.
    # The four-plane cubic uses anchors up to two pitches away along Y. Global
    # reach selection or abstention can still affect the separate whole-grid score.
    dx, dy = PLANES.step + 1, 2 * PLANES.step
    expanded = ndi.maximum_filter(footprint, size=(2 * dx + 1, 2 * dy + 1), mode="constant")
    return np.broadcast_to(expanded[:, :, None], SIZE).copy()


def challenge(seed: int, scenario: str) -> tuple[Phantom, np.ndarray | None]:
    """Return observations and an optional region. The scorer intersects it with HIDDEN."""
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario {scenario!r}")
    case = phantom(
        seed,
        damaged=scenario in ("damage", "weak", "absent", "shift", "mixed"),
        weak=scenario == "weak",
        missing=scenario == "absent",
        shift=int(scenario == "shift"),
        warp=scenario == "local_warp",
    )
    if scenario == "local_warp":
        # Retain the exact V17 reporting tile so the abrupt seam can be compared.
        region = np.zeros(SIZE, dtype=bool)
        region[23:27, 20:35, :] = True
        return case, region
    if scenario not in ("smooth_warp", "mixed"):
        return case, None

    # Both conditions receive exactly the same secondary corruption. Read only
    # acquired columns, padding with background instead of wrapping at the ends.
    assert case.cross is not None
    shift = _displacement(seed)
    source = np.arange(SIZE[2]) - shift[:, :, None]
    cross = np.take_along_axis(case.cross, source.clip(0, SIZE[2] - 1), axis=2)
    cross[(source < 0) | (source >= SIZE[2])] = 0
    return replace(case, cross=cross), _region(shift)
