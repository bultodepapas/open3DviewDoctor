"""Constrained multi-contrast disc fitting. V15/V16 drawings never enter this step."""

import os
import sys
from pathlib import Path

import numpy as np
from reference import BONES, DISCS, FIT, check, inventory, load_views, put, save, sealed, surfaces
from scipy import ndimage as nd

# isort: split
from disc13 import adjacency, arc_support, ramp, smooth, unit

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh
from trasluz.mesh.contact import self_crossings
from trasluz.mesh.distance import distance_to_surface

STEPS = np.arange(0, 2.61, 0.2)
OPTIONS = ("original", "signal", "joint", "outer")


def local_views(views):
    for v, reg in views.values():
        axes = [i for i in range(3) if i != v.axis] + [v.axis]
        yield (
            Volume(
                v.image.data.transpose(axes), np.linalg.inv(reg) @ v.image.affine[:, axes + [3]]
            ),
            v.thickness,
        )


def bounded(original, motion, limit):
    """Carry an indexed field, never smooth an entire organ or move a shared point."""
    graph = adjacency(original)
    t = original.triangles
    base = original.area_vectors()
    area2 = (base * base).sum(1)
    length = np.linalg.norm(motion, axis=1)
    gain = np.minimum(1, np.maximum(0, limit - 0.115) / np.maximum(length, 1e-9))
    gain = np.minimum(gain, smooth(graph, gain, 2))
    # Irregular triangulation needs a differentiable field in space. Diffusing
    # per vertex alone can flip narrow adjacent triangles near a locked contact.
    q = (original.points - original.points.min(0)) / 0.56 + 4
    dims = np.ceil(q.max(0)).astype(int) + 5
    coords = tuple(np.rint(q).astype(int).T)

    def filtered(sample):
        field = np.zeros(dims)
        np.add.at(field, coords, sample)
        return nd.gaussian_filter(field, 1.7)

    density = filtered(np.ones(len(q)))
    delta = motion * gain[:, None]
    val = np.stack([nd.map_coordinates(filtered(x), q.T, order=3) for x in delta.T], axis=1)
    motion = val / np.maximum(nd.map_coordinates(density, q.T, order=3)[:, None], 1e-7)
    gain = np.clip((limit - 0.115) / np.maximum(np.linalg.norm(motion, axis=1), 1e-9), 0, 1)
    for _ in range(40):
        m = TriangleMesh(original.points + motion * gain[:, None], t)
        vec = m.area_vectors()
        bad = ((vec * base).sum(1) < 0.29 * area2) | ((vec * vec).sum(1) > 6.0 * area2)
        if not bad.any():
            ids = self_crossings(m, tolerance_mm=1e-6)
            if not len(ids):
                return m
            bad[ids.ravel()] = True
        if _ in (0, 12, 29, 39):
            print("damping", _, bad.sum(), flush=True)
        slow = np.ones(len(length))
        slow[t[bad].ravel()] = 0.50
        shade = np.zeros(dims)
        shade[tuple(np.rint(q[slow < 1]).astype(int).T)] = 1
        damp = nd.gaussian_filter(shade, 2.5)
        gain *= 1 - np.minimum(0.42, nd.map_coordinates(damp, q.T, order=1) * 98)
        if _ > 24:
            gain *= 0.75
    raise ValueError("Cannot preserve faces")


def frame(m):
    z = np.linalg.eigh(np.cov(m.points.T))[1][:, 0]
    if z[2] < 0:
        z = -z
    g = adjacency(m)
    n = unit(smooth(g, m.point_normals(), 4))
    return g, n, z


def barriers(parts, key):
    p = parts[key].points
    gaps = {}
    for k, m in parts.items():
        if k == key:
            continue
        lo = m.points.min(0) - 3.2
        hi = m.points.max(0) + 3.2
        ids = np.flatnonzero(((p >= lo) & (p <= hi)).all(1))
        if not len(ids):
            continue
        gap = np.full(len(p), np.inf)
        gap[ids] = distance_to_surface(p[ids], m)
        gaps[k] = gap
    return gaps


def alternatives(parts, key, views):
    m = parts[key]
    i = DISCS.index(key)
    g, n, z = frame(m)
    p = m.points
    dot = n @ z
    gaps = barriers(parts, key)
    limit = np.min(list(gaps.values()), axis=0)
    space = np.where(dot > 0, gaps[BONES[i]], gaps[BONES[i + 1]])
    cap = ramp(abs(dot), 0.32, 0.82) * (1 - ramp(space, 2.5, 3.6))
    # Evaluate each modality on its actual plane, offsetting for obliquity.
    value = np.zeros((len(p), len(STEPS)))
    weight = np.zeros(len(p))
    positive = np.zeros_like(value)
    for vol, thick in views:
        contrast, w = arc_support(vol, thick, p, n, STEPS)
        value += w[:, None] * contrast
        weight += w
        positive += (contrast > contrast[:, :1] + 0.055) & (w[:, None] > 0.13)
    strength = smooth(g, value, 8) / (0.15 + smooth(g, weight, 8)[:, None])
    improvement = strength - strength[:, :1]
    corroboration = smooth(g, positive, 7)
    good = (corroboration > 1.06) & (improvement > 0.04) & (STEPS[None, :] <= limit[:, None] - 0.10)
    benefit = improvement - 0.027 * STEPS[None, :]
    best = np.argmax(np.where(good, benefit, 0), axis=1)
    reach = smooth(g, STEPS[best], 10)
    rim = (1 - ramp(abs(dot), 0.25, 0.76)) * np.minimum(0.78, reach)
    # Two responses to weak junction contrast. Zeros outside actual sampled slabs
    # have no say. Resist movement where another rim dominates.
    pair = cap * np.minimum(2.38, np.maximum(space - 0.16, 0))
    pair = smooth(g, pair, 6) * ramp(abs(dot), 0.2, 0.64)
    band = smooth(g, np.minimum(1, weight), 9)
    supported = ramp(band, 0.04, 0.60)
    at = np.rint(pair / 0.2).astype(int)
    delta = improvement[np.arange(len(p)), at]
    preference = smooth(g, ramp(delta, -0.15, 0.13), 7)
    axial = np.sign(dot)[:, None] * z
    radial = unit(n - dot[:, None] * z)
    # Fair only high-frequency normal displacement. Keep sharp peripheral geometry.
    fair = smooth(g, p, 6) - p
    relax = n * np.clip((fair * n).sum(1), -0.18, 0.18)[:, None] * 0.59
    moves = {
        "signal": n * (cap * reach + rim)[:, None] + relax,
        "joint": axial * (pair * supported * (0.16 + 0.64 * preference))[:, None]
        + radial * rim[:, None]
        + relax,
        "outer": axial * (pair * supported * (0.66 + 0.33 * preference))[:, None]
        + radial * rim[:, None]
        + relax,
    }
    proposals = {k: bounded(m, move, limit) for k, move in moves.items()}
    log = {
        "corroborated": int((best > 0).sum()),
        "samples": len(p),
        "fixed": int((limit <= 0.115).sum()),
        "shift_mm": {
            k: np.percentile(np.linalg.norm(other.points - p, axis=1), [50, 95, 100]).tolist()
            for k, other in proposals.items()
        },
    }
    return proposals, log


def run(out, volumes):
    check(out)
    orig = surfaces(out / "assembly.npz")
    trials = {k: {} for k in OPTIONS[1:]}
    info = {}
    inputs = list(local_views(load_views(out, volumes, FIT)))
    for key in DISCS:
        candidates, info[key] = alternatives(orig, key, inputs)
        for name, part in candidates.items():
            trials[name][key] = part
        print(key, info[key], flush=True)
    put(out / "fields.json", info)
    for name, candidate in trials.items():
        file = out / (name + ".npz")
        save(file, candidate)
        report = inventory(out, orig | candidate)
        put(
            out / (name + "-audit.json"),
            dict(report, trial=sealed(file), parent=sealed(out / "assembly.npz")),
        )
        print(name, report["passed"], report["failures"], flush=True)
        if not report["passed"]:
            raise ValueError("Rejected trial")


def read_options(out):
    main = surfaces(out / "assembly.npz")
    models = {"original": main}
    for name in OPTIONS[1:]:
        report = document_audit(out, name)
        path = out / (name + ".npz")
        if (
            not report["passed"]
            or report["trial"] != sealed(path)
            or report["parent"] != sealed(out / "assembly.npz")
        ):
            raise ValueError("Unverified trial")
        models[name] = main | surfaces(path)
    return models


def document_audit(out, name):
    from reference import document

    return document(out / (name + "-audit.json"))


if __name__ == "__main__":
    os.umask(0o077)
    run(*map(Path, sys.argv[1:]))
