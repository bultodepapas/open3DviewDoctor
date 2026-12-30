"""Synthetic single-object sections. Compare fixed-grid and moving-frame interpolation.

Run this file from the project environment and redirect stdout to shapes.json.
Nothing in the solver knows the phantom, seed, group or hidden planes.
"""

import json
import platform
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
import scipy
from scipy import ndimage as ndi

from trasluz.core.volume import Volume
from trasluz.prepare import interpolate_labels

STEP = 5
GROUPS = ("tendon", "muscle", "organ", "connective_sheet")
CASES = ("oblique", "aligned", "alias", "split", "missing")
SEEDS = range(23100, 23108)


def inside(distance):
    """Closed foreground at exact boundary ties, including roundoff in pixel units."""
    return distance >= -1.0e-10


@dataclass(frozen=True)
class Proposal:
    mask: np.ndarray
    disagreement: np.ndarray  # two transported endpoints vote differently
    decisions: tuple[str, ...]  # per gap, rejected planes are unknown


def _root(matrix):
    values, vectors = np.linalg.eigh(matrix)
    return (vectors * np.sqrt(values)) @ vectors.T


def _transport(a, b):
    """Symmetric positive map F with F a F^T = b. No principal-axis sign choice."""
    root = _root(a)
    inverse = np.linalg.inv(root)
    return inverse @ _root(root @ b @ root) @ inverse


def _section(mask):
    if not mask.any():
        return "empty"
    if mask[[0, -1]].any() or mask[:, [0, -1]].any():
        return "clipped"
    if ndi.label(mask)[1] != 1:
        return "split"
    pixels = np.argwhere(mask)
    if len(pixels) < 5:
        return "tiny"
    centre = pixels.mean(axis=0)
    offsets = pixels - centre
    # Include the second moment of each unit square so even a line has finite width.
    covariance = offsets.T @ offsets / len(pixels) + np.eye(2) / 12
    distance = ndi.distance_transform_edt(mask) - ndi.distance_transform_edt(~mask)
    return centre, covariance, distance - 0.5 * np.sign(distance)


def interpolate(masks, *, translation_only=False, positions=None):
    """Boolean sections at integer plane indices, by default every fifth plane."""
    if masks.dtype != bool or masks.ndim != 3 or len(masks) < 2 or min(masks.shape[1:]) < 3:
        raise ValueError("Expected at least two boolean masks with an interior")
    if positions is None:
        positions = np.arange(len(masks)) * STEP
    positions = np.asarray(positions)
    if (
        positions.shape != (len(masks),)
        or positions.dtype.kind not in "iu"
        or positions[0] != 0
        or np.any(positions[1:] <= positions[:-1])
        or np.any(np.diff(positions) > STEP)
    ):
        raise ValueError("Expected increasing plane indices from zero with gaps of at most five")
    positions = positions.astype(int)
    result = np.zeros((positions[-1] + 1, *masks.shape[1:]), bool)
    result[positions] = masks
    disagreement = np.zeros_like(result)
    decisions = []
    for index, (left, right) in enumerate(pairwise(map(_section, masks))):
        start, stop = positions[index : index + 2]
        step = stop - start
        if step == 1:
            decisions.append("observed")
            continue
        if isinstance(left, str) or isinstance(right, str):
            decisions.append(left if isinstance(left, str) else right)
            continue
        p, a, da = left
        q, b, db = right
        if np.linalg.norm(p - q) > min(1.5 * STEP, 3 * step):
            decisions.append("jump")
            continue
        transform = np.eye(2) if translation_only else _transport(a, b)
        gap = slice(start + 1, stop)
        for k in range(1, step):
            t = k / step
            centre = (1 - t) * p + t * q
            # Invert the interpolated forward map to pull both distance fields
            # into the moving frame with a single bilinear sampling per endpoint.
            first = np.linalg.inv((1 - t) * np.eye(2) + t * transform)
            second = transform @ first
            d0 = ndi.affine_transform(da, first, p - first @ centre, order=1, cval=-1)
            d1 = ndi.affine_transform(db, second, q - second @ centre, order=1, cval=-1)
            result[start + k] = inside((1 - t) * d0 + t * d1)
            disagreement[start + k] = inside(d0) != inside(d1)

        # Fail closed on disconnected volumes or strong shape conflict. Both
        # thresholds are synthetic heuristics, not statistical confidence levels.
        if ndi.label(result[start : stop + 1])[1] != 1:
            decisions.append("disconnected")
        elif disagreement[gap].sum() > 0.5 * result[gap].sum():
            decisions.append("conflict")
        else:
            decisions.append("filled")
            continue
        result[gap] = False
        disagreement[gap] = False
    return Proposal(result, disagreement, tuple(decisions))


def phantom(seed, group, case):
    """Analytic isolated cross-sections in a slab, including two negative controls."""
    if case not in CASES or group not in GROUPS:
        raise ValueError((group, case))
    rng = np.random.default_rng(seed)
    z, y, x = np.ogrid[:31, :64, :64]
    h = z - 15
    phase, direction = rng.uniform(-np.pi, np.pi, 2)
    speed = 0 if case == "aligned" else rng.uniform(0.65, 1.0)
    dx = speed * (h * np.cos(direction) + 1.3 * np.sin(h / 7 + phase))
    dy = speed * (h * np.sin(direction) + 1.2 * np.cos(h / 6 + phase))
    if case == "alias":
        # An unobserved excursion which vanishes exactly at every observation.
        dy += 4 * np.sin(np.pi * (z % STEP) / STEP) ** 2
    angle = phase + 0.025 * h
    u = (x - 31.5 - dx) * np.cos(angle) + (y - 31.5 - dy) * np.sin(angle)
    v = (y - 31.5 - dy) * np.cos(angle) - (x - 31.5 - dx) * np.sin(angle)
    width = 1 + 0.18 * np.sin(h / 6 + phase)
    if group == "tendon":
        field = (u / (2.2 * width)) ** 2 + (v / 1.7) ** 2
    elif group == "muscle":
        field = (u / (8.8 * width)) ** 2 + ((v + 0.23 * u) / 5) ** 2 + (h / 19) ** 4
    elif group == "organ":
        field = (u / 8) ** 2 + ((v - 0.055 * u**2) / (7 * width)) ** 2 + (h / 18) ** 2
    else:
        field = (u / 10) ** 8 + ((v - 0.02 * u**2) / (1.65 * width)) ** 2
    mask = field <= 1
    if case == "split":
        mask[15, 3:6, 3:6] = True
    if case == "missing":
        mask[15] = False
    return mask


def control(masks):
    """Project cubic signed-distance fill on the same slab. Drop replicated ends."""
    volume = Volume(masks.astype(np.uint8), np.diag([STEP, 1, 1, 1]))
    grid = interpolate_labels(volume, target_spacing_mm=1.0).volume.data
    margin = STEP // 2
    return grid[margin:-margin].astype(bool)


def score(seed, group, case):
    truth = phantom(seed, group, case)
    sections = truth[::STEP].copy()
    sections.flags.writeable = False
    baseline = control(sections)
    shifted = interpolate(sections, translation_only=True)
    proposal = interpolate(sections)
    if not all(
        np.array_equal(m[::STEP], sections) for m in (baseline, shifted.mask, proposal.mask)
    ):
        raise RuntimeError("Changed an observed plane")
    hidden = np.arange(len(truth)) % STEP != 0
    accepted = np.repeat(np.array(proposal.decisions) == "filled", STEP - 1)
    before = (baseline != truth)[hidden]
    after = (proposal.mask != truth)[hidden]
    additions = (proposal.mask & ~truth)[hidden]
    return Counter(
        control_errors=int(before.sum()),
        translation_errors=int((shifted.mask[hidden] != truth[hidden]).sum()),
        translation_filled_gaps=shifted.decisions.count("filled"),
        transport_errors=int(after.sum()),
        false_additions=int(additions.sum()),
        false_omissions=int(after.sum() - additions.sum()),
        hidden_foreground=int(truth[hidden].sum()),
        filled_control_errors=int(before[accepted].sum()),
        filled_transport_errors=int(after[accepted].sum()),
        disputed_voxels=int(proposal.disagreement.sum()),
        disputed_errors=int((after & proposal.disagreement[hidden]).sum()),
        better=int(after.sum() < before.sum()),
        tied=int(after.sum() == before.sum()),
        worse=int(after.sum() > before.sum()),
    ), Counter(proposal.decisions)


def benchmark(seeds=SEEDS):
    results = {}
    for case in CASES:
        results[case] = {}
        for group in GROUPS:
            counts, decisions = Counter(), Counter()
            for seed in seeds:
                errors, gaps = score(seed, group, case)
                counts.update(errors)
                decisions.update(gaps)
            results[case][group] = {**counts, "gaps": dict(decisions)}
    return {
        "protocol": "Analytic single-object masks, 31x64x64, every fifth plane observed",
        "metric": "Hidden voxel symmetric difference. Rejected gaps count as empty.",
        "seeds": list(seeds),
        "environment": {
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
        },
        "results": results,
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
