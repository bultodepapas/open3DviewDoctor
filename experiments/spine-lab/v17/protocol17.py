"""Spine Lab V17. Synthetic observations, shared interpolation and development run only."""

from __future__ import annotations

import importlib
import json
import sys
from dataclasses import dataclass

import numpy as np
from scipy import ndimage as ndi

from trasluz.core.volume import Volume
from trasluz.prepare import interpolate_labels

PLANES = slice(2, None, 5)
SIZE = (55, 55, 65)
LABELS = (1, 2, 3)
HIDDEN = np.ones(SIZE, dtype=bool)
HIDDEN[PLANES] = False
HIDDEN[:, PLANES] = False
HIDDEN.flags.writeable = False


@dataclass(frozen=True)
class Phantom:
    truth: np.ndarray
    primary: np.ndarray
    image: np.ndarray
    cross: np.ndarray | None
    baseline: np.ndarray


def fill(primary: np.ndarray) -> np.ndarray:
    """Apply the project's standard gap filling with native centres at 2, 7, ... ."""
    affine = np.diag([5.0, 1.0, 1.0, 1.0])
    affine[0, 3] = 2.0
    volume = interpolate_labels(Volume(primary, affine), target_spacing_mm=1.0).volume
    if not np.allclose(volume.affine, np.eye(4)) or not np.array_equal(
        volume.data[PLANES], primary
    ):
        raise ValueError("Filling changed the grid or the native labels")
    return volume.data


def blocks(seed: int) -> np.ndarray:
    """Three asymmetric rounded solids with a thin middle layer and shared interfaces."""
    rng = np.random.default_rng(seed)
    x, y, z = np.ogrid[: SIZE[0], : SIZE[1], : SIZE[2]]
    x = x - rng.uniform(25, 29)
    y = y - rng.uniform(25, 29)
    u = x + rng.uniform(-0.16, 0.16) * y + 1.1 * np.sin((z - 30) / 12)
    v = y - 0.05 * x + rng.uniform(-2, 2) * np.cos(z / 11)
    mid = 32 + rng.uniform(-0.12, 0.12) * x + 0.06 * y + 0.005 * x**2
    half = rng.uniform(2.6, 3.9) + 0.6 * np.sin((y + x / 4) / 6)
    regions = np.where(z < mid - half, 1, np.where(z > mid + half, 3, 2))
    out = np.zeros(SIZE, dtype=np.uint8)
    for label in LABELS:
        r = rng.uniform(13.5, 17.5)
        s = rng.uniform(10, 14)
        power = rng.uniform(2.0, 3.5)
        waist = 1 if label == 2 else 1 - 0.07 * np.sin((z - mid) / 6) ** 2
        edge = (np.abs(u) / (r * waist)) ** power + (np.abs(v) / s) ** power
        cap = (np.maximum(np.abs(z - mid) - 17, 0) / 7) ** 2
        out[(regions == label) & (edge + cap <= 1)] = label
    return out


def phantom(seed: int, *, damaged=False, shift=0, missing=False, weak=False, warp=False) -> Phantom:
    """Derive each observation only from its own planes. Never blur across hidden planes."""
    truth = blocks(seed)
    primary = truth[PLANES].copy()
    rng = np.random.default_rng(seed + 1700)
    levels = [20, 119, 154, 98] if not weak else [20, 34, 40, 33]
    clean = np.take(np.array(levels, dtype=np.float32), primary)
    image = ndi.gaussian_filter(clean, (0, 0.7, 0.7))
    image += rng.normal(0, 6, primary.shape).astype(np.float32)
    if damaged:
        # A cut and an overhang on exposed walls, away from the shared interfaces.
        for ix, label, dz in ((4, 1, -12), (5, 2, 0), (6, 3, 12)):
            middle = 32 + dz + int(rng.integers(-1, 2))
            for iz in range(middle - 2, middle + 3):
                line = primary[ix, :, iz]
                inside = np.flatnonzero(line == label)
                if len(inside) < 8:
                    continue
                lo, hi = inside[0], inside[-1]
                if label == 3 and not np.any(line[hi + 1 : hi + 4]):
                    line[hi + 1 : hi + 4] = label
                elif label != 3 and lo and not line[lo - 1]:
                    line[lo : lo + 3] = 0
    cross = None if missing else truth[:, PLANES].copy()
    if cross is not None and shift:
        cross = ndi.shift(cross, (shift, 0, 0), order=0, mode="constant", cval=0)
    if cross is not None and warp:
        # Local misalignment that shared lines alone cannot detect.
        cross[23:27, 4:7] = ndi.shift(cross[23:27, 4:7], (0, 0, 3), order=0)
    return Phantom(truth, primary, image, cross, fill(primary))


def candidate(code: str, case: Phantom) -> tuple[np.ndarray, dict]:
    if code not in ("i", "j", "k"):
        raise ValueError(code)
    args = [
        case.primary,
        case.image if code == "i" else None,
        case.cross if code == "k" else None,
        case.baseline,
    ]
    for arg in args:
        if arg is not None:
            arg.flags.writeable = False
    labels, notes = importlib.import_module(code).propose(*args)
    if labels.dtype != np.uint8 or labels.shape != SIZE or set(np.unique(labels)) != {0, *LABELS}:
        raise ValueError("Invalid dense proposal")
    if code != "i" and not np.array_equal(labels[PLANES], case.primary):
        raise ValueError("A frozen plane changed")
    if not isinstance(notes, dict):
        raise TypeError("Expected a decision record")
    json.dumps(notes, allow_nan=False)
    return labels, notes


def development(code: str) -> None:
    for name, options in [
        ("clean", {}),
        ("damage", {"damaged": True}),
        ("shift", {"shift": 2}),
        ("absent", {"missing": True, "damaged": True}),
    ]:
        case = phantom(17, **options)
        labels, notes = candidate(code, case)
        print(name, json.dumps(notes, ensure_ascii=False))
        for tag, arr in (("base", case.baseline), (code, labels)):
            wrong = arr != case.truth
            print(tag, "wrong total", int(wrong.sum()), "wrong hidden", int(wrong[HIDDEN].sum()))


if __name__ == "__main__":
    development(sys.argv[1])
