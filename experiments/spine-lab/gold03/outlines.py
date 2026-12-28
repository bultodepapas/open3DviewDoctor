"""Local, outward-only review of the whole-disc rim on a checked GOLD 02 copy."""

import sys
from pathlib import Path

import numpy as np
from scipy import ndimage as nd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gold"))
from propose import barriers, bounded, frame, local_views
from recheck import protect
from reference import DISCS, check, load_views, original_files, put, save, sealed
from rescan import SERIES, previous
from seal_gold import check as released

# isort: split
from canonical import copy_checked
from disc13 import ramp, slab, smooth, unit

from trasluz.mesh.surface import mesh_stats

SEARCH = np.arange(-7, 20) * 0.2
SHIFTS = SEARCH[7:-5]
METHODS = {"prior": 0.0, "short": 0.48, "rim": 1.0, "broad": 1.35}


def stage(old, out, volumes):
    if out.is_symlink() or old.resolve() == out.resolve() or released(old)["edition"] != "GOLD 02":
        raise ValueError("Expected a separate GOLD 02 parent")
    out.mkdir(exist_ok=True, mode=0o700)
    for name in sorted(original_files(old) | {"parent.json"}):
        copy_checked(old / name, out / name)
    for src, dst in (
        ("gold.npz", "prior.npz"),
        ("gold.json", "prior.json"),
        ("gold-audit.json", "prior-check.json"),
        ("release.json", "previous-release.json"),
    ):
        copy_checked(old / src, out / dst)
    previous(out)
    check(out)
    load_views(out, volumes, SERIES)


def flank(profile):
    # A candidate must leave a sustained low-signal region, not enter one.
    i = np.arange(7, len(SEARCH) - 5)
    inside = (profile[:, i - 2] + profile[:, i - 4]) / 2
    outside = (profile[:, i + 2] + profile[:, i + 4]) / 2
    change = outside - inside
    narrow = profile[:, i + 2] - profile[:, i - 2]
    consistent = np.sqrt(np.maximum(change, 0) * np.maximum(narrow, 0))
    # Penalise crossing a brighter barrier on the way to a more distant edge.
    ridge = np.maximum.accumulate(profile[:, 6:], axis=1)[:, i - 6] - inside
    return (
        np.tanh(consistent / 0.16)
        * ramp(0.59 - inside, 0, 0.36)
        * np.exp(-np.maximum(ridge - 0.055, 0) * 6)
    )


def evidence(image, thick, p, n):
    q, ok = slab(image, p, thick)
    plane = np.rint(q[:, 2])
    axes = n @ image.direction
    slant = axes[:, 2].copy()
    axes[:, 2] = 0
    proj = np.linalg.norm(axes, axis=1)
    z = (plane - q[:, 2]) * image.spacing[2]
    use = np.flatnonzero(
        ok
        & (proj > 0.79)
        & np.all((q[:, :2] > 20) & (q[:, :2] < np.asarray(image.shape[:2]) - 21), axis=1)
    )
    scores = np.zeros((len(q), len(SHIFTS)))
    weight = np.zeros(len(q))
    if len(use):
        base = q[use].copy()
        base[:, 2] = plane[use]
        offset = (SEARCH - z[use, None] * slant[use, None]) / proj[use, None]
        samples = (
            base[:, None, :] + offset[:, :, None] * (unit(axes[use]) / image.spacing)[:, None, :]
        )
        data = nd.map_coordinates(image.data, samples.transpose(2, 0, 1), order=1, output=float)
        scores[use] = flank(data / max(np.percentile(image.data[::4, ::4, :], 99), 1e-7))
        weight[use] = proj[use] ** 2 * np.exp(-0.5 * (z[use] / 1.28) ** 2)
    return scores, weight


def field(mesh, views):
    g, n, z = frame(mesh)
    p = mesh.points
    total = np.zeros(len(p))
    raw = np.zeros((len(p), len(SHIFTS)))
    for image, thick in local_views(views):
        scores, w = evidence(image, thick, p, n)
        total += w
        raw += w[:, None] * scores
    confidence = smooth(g, total, 20)
    val = smooth(g, raw, 20) / (0.06 + confidence[:, None])
    gain = val - val[:, 0:1] - 0.023 * SHIFTS - 0.009 * SHIFTS**2
    at = gain.argmax(1)
    ids = np.arange(len(p))
    strength = ramp(gain[ids, at], 0.01, 0.18) * ramp(confidence, 0.045, 0.39)
    # Tangential to the disc mid-plane, leaving both caps and the canal-facing sector alone.
    tangent = unit(n - (n @ z)[:, None] * z)
    rim = 1 - ramp(abs(n @ z), 0.38, 0.77)
    posterior = 1 - ramp(tangent[:, 1], 0.45, 0.86)
    gate = posterior * rim
    move = smooth(g, SHIFTS[at] * strength * gate, 15) * gate
    return tangent * move[:, None], gate


def propose(out, volumes):
    parts = previous(out)
    stacks = load_views(out, volumes, ("source", "cross", "ax3", "ax4", "ax5"))
    for key in reversed(DISCS):
        m = parts[key]
        field_mm, gate = field(m, stacks)
        clearance = np.min(list(barriers(parts, key).values()), axis=0)
        limit = 0.115 + np.minimum(2.65, np.maximum(0, clearance - 0.23) * 0.78) * gate
        trials = {}
        for name, scale in METHODS.items():
            if scale == 0:
                continue
            candidate = bounded(m, scale * field_mm, limit)
            result, repair = protect(candidate, m)
            locked = gate == 0
            if (
                not np.array_equal(result.points[locked], m.points[locked])
                or not mesh_stats(result).watertight
            ):
                raise ValueError("Protected vertex changed or mesh opened")
            dist = np.linalg.norm(result.points - m.points, axis=1)
            path = out / (key + "-" + name + ".npz")
            trials[name] = {
                "digest": save(path, {key: result}),
                "max": float(dist.max()),
                "over_quarter": int((dist > 0.25).sum()),
                "repair": repair,
            }
            print(key, name, round(float(dist.max()), 3), int((dist > 0.25).sum()), flush=True)
        put(out / (key + "-trials.json"), {"prior": sealed(out / "prior.npz"), "models": trials})


if __name__ == "__main__":
    {"stage": stage, "propose": propose}[sys.argv[1]](*map(Path, sys.argv[2:]))
