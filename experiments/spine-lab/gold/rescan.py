"""Paired native-plane refinement of a frozen GOLD reference, on a new copy."""

import os
import sys
from pathlib import Path

import numpy as np
from propose import barriers, bounded, local_views
from reference import (
    BONES,
    DISCS,
    FIT,
    TEST,
    check,
    document,
    load_views,
    original_files,
    save,
    sealed,
    surfaces,
)
from scipy import ndimage as nd
from seal_gold import check as check_previous

# isort: split
from canonical import copy_checked
from disc13 import adjacency, ramp, slab, smooth, unit

from trasluz.mesh import TriangleMesh

NEURAL = ("spinal_canal", "spinal_cord")
TARGETS = DISCS + NEURAL + BONES
SERIES = FIT + TEST
TRIALS = ("prior", "gentle", "local")
# Orientations are paired where contrast-specific native planes are available.
# Hold the complement back from fields and selection. Indices here are zero-based.
PARITY = {
    "source": 0,
    "stir": 1,
    "cross": 0,
    "t1": 0,
    "ax3": 0,
    "ax4": 0,
    "ax5": 0,
    "fit3": 1,
    "fit4": 1,
    "fit5": 1,
}


def stage(old, out, volumes):
    info = check_previous(old)
    if (
        info.get("edition", "GOLD 01") != "GOLD 01"
        or out.resolve() == old.resolve()
        or out.is_symlink()
    ):
        raise ValueError("Require separate GOLD 01 and unused edition")
    out.mkdir(mode=0o700, exist_ok=True)
    for name in sorted(original_files(old) | {"parent.json"}):
        copy_checked(old / name, out / name)
    for name, target in [
        ("gold.npz", "prior.npz"),
        ("gold.json", "prior.json"),
        ("release.json", "previous-release.json"),
        ("gold-audit.json", "prior-check.json"),
    ]:
        copy_checked(old / name, out / target)
    check(out)
    load_views(out, volumes, SERIES)
    previous(out)


def previous(out):
    g = check(out)
    rel = document(out / "previous-release.json")
    old = document(out / "prior.json")
    if (
        old["source"] != sealed(out / "parent.json")
        or rel["files"]["gold.json"] != sealed(out / "prior.json")
        or rel["files"]["gold.npz"] != sealed(out / "prior.npz")
        or old["assembly"] != rel["files"]["gold.npz"]
        or rel["files"]["gold-audit.json"] != sealed(out / "prior-check.json")
        or not document(out / "prior-check.json")["passed"]
    ):
        raise ValueError("Changed prior assembly")
    p = surfaces(out / "prior.npz")
    if g["parts"].keys() != p.keys():
        raise ValueError("Incomplete inventory")
    return p


# Local profile step in physical millimetres. Never interpolate between acquired slices.
T = np.arange(-10, 11) * 0.2
SHIFTS = T[4:-4]


def support(image, thick, parity, p, n):
    q, ok = slab(image, p, thick)
    plane = np.rint(q[:, 2])
    dn = n @ image.direction
    slant = dn[:, 2].copy()
    dn[:, 2] = 0
    proj = np.linalg.norm(dn, axis=1)
    offset = plane - q[:, 2]
    ok &= (plane % 2 == parity) & (proj > 0.78) & (np.abs(offset) < 0.44)
    ok &= np.all((q[:, :2] > 12) & (q[:, :2] < np.asarray(image.shape[:2]) - 13), axis=1)
    idx = np.flatnonzero(ok)
    values = np.zeros((len(p), len(SHIFTS)))
    weights = np.zeros(len(p))
    if not len(idx):
        return values, weights
    depth = offset[idx] * image.spacing[2]
    axis = unit(dn[idx]) / image.spacing
    delta = (T[None, :] - depth[:, None] * slant[idx, None]) / proj[idx, None]
    pts = q[idx].copy()
    pts[:, 2] = plane[idx]
    coords = pts[:, None, :] + delta[:, :, None] * axis[:, None, :]
    signal = nd.map_coordinates(image.data, coords.transpose(2, 0, 1), order=1, output=float)
    # Require similar polarity at narrow and wide scales to discourage oscillatory edges.
    narrow = signal[:, 6:-2] - signal[:, 2:-6]
    wide = signal[:, 8:] - signal[:, :-8]
    change = np.sqrt(np.maximum(0, narrow * wide))
    # Normalize by local dynamic range with a within-plane floor.
    floor = np.percentile(image.data[::5, ::5, parity::2], 98) * 0.20
    local = np.maximum(floor, np.ptp(signal, axis=1))
    values[idx] = np.tanh(change / np.maximum(local[:, None] * 0.85, 1e-6))
    weights[idx] = np.exp(-0.5 * (depth / 1.10) ** 2) * proj[idx] ** 2
    return values, weights


def displacement(key, mesh, views, reverse=False):
    graph = adjacency(mesh)
    n = unit(smooth(graph, mesh.point_normals(), 5))
    scores = np.zeros((len(n), len(SHIFTS)))
    positive = np.zeros_like(scores)
    count = np.zeros(len(n))
    for name, (image, thick) in views.items():
        val, w = support(image, thick, PARITY[name] ^ int(reverse), mesh.points, n)
        count += w
        scores += val * w[:, None]
        positive += (val > val[:, 6:7] + 0.036) * (w[:, None] > 0.15)
    # Use graph neighbourhoods, never free-space nearest neighbours across a thin wall.
    w = smooth(graph, count, 11)
    score = smooth(graph, scores, 11) / (0.065 + w[:, None])
    gains = score - score[:, 6:7]
    support_count = smooth(graph, positive, 11)
    cost = 0.043 * SHIFTS**2 + 0.014 * abs(SHIFTS)
    advantage = gains - cost
    pick = np.argmax(advantage, axis=1)
    x = np.arange(len(n))
    move = SHIFTS[pick]
    confidence = ramp(advantage[x, pick], 0.004, 0.095) * ramp(w, 0.04, 0.47)
    confidence *= 0.46 + 0.54 * ramp(support_count[x, pick], 0.30, 1.35)
    # Keep the broad disc and its dark rim when a single partial-volume edge is strong.
    change = move * confidence
    if key in DISCS:
        z = np.linalg.eigh(np.cov(mesh.points.T))[1][:, 0]
        change = np.maximum(change, -0.48 + 0.22 * ramp(abs(n @ z), 0.45, 0.78))
    shift = smooth(graph, change, 12)
    # A small, gated correction of roughness in high support regions.
    detail = ((smooth(graph, mesh.points, 6) - mesh.points) * n).sum(1)
    shift += 0.35 * np.clip(detail, -0.16, 0.16) * ramp(w, 0.12, 0.7)
    ceiling = 0.48 if key in NEURAL else 0.63
    return n * np.clip(shift, -ceiling, ceiling)[:, None], int((confidence > 0.15).sum())


def candidate(out, volumes, keys, reverse=False):
    prior = previous(out)
    views = dict(zip(SERIES, local_views(load_views(out, volumes, SERIES)), strict=True))
    for key in keys:
        if key not in TARGETS:
            raise ValueError("Invalid target")
        m = prior[key]
        motion, count = displacement(key, m, views, reverse)
        limit = np.min(list(barriers(prior, key).values()), axis=0)
        # Both neighbours may move in the same edition. Spend less than half each.
        other = bounded(m, motion, 0.44 * np.minimum(limit, 5.0) + 0.06)
        diff = np.linalg.norm(other.points - m.points, axis=1)
        print(
            key, len(m.points), count, np.round(np.percentile(diff, [50, 95, 100]), 4), flush=True
        )
        save(out / (key + ".npz"), {key: other})


def versions(out, key, m):
    other = surfaces(out / (key + ".npz"))[key]
    if not np.array_equal(other.triangles, m.triangles):
        raise ValueError("Topology differs")
    return {
        "prior": m,
        "gentle": TriangleMesh(0.5 * (other.points + m.points), m.triangles),
        "local": other,
    }


if __name__ == "__main__":
    os.umask(0o077)
    mode = sys.argv[1]
    if mode == "stage":
        stage(*map(Path, sys.argv[2:]))
    elif mode in ("propose", "reverse"):
        candidate(*map(Path, sys.argv[2:4]), sys.argv[4:] or TARGETS, reverse=mode == "reverse")
