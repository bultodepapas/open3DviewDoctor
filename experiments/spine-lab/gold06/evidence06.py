"""Sample actual acquired slabs. An intensity transition is not a tissue label."""

import json
import sys
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB / "gold05"))
from local05 import document, load_views, local_views, put, sealed, surfaces
from release05 import verify

# isort: split
from canonical import copy_checked
from limits04 import Limits

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import load_nifti
from trasluz.segment.spine import CLASSES, OFFSET

ORIENT = {"sagittal": 1, "coronal": 2, "axial": 4}
BITS = np.array([i.bit_count() for i in range(8)], "u1")
PALETTE = [
    ["Sin corte", "7d8597"],
    ["Borde débil", "a397ca"],
    ["Borde en 1 dirección", "e9c27a"],
    ["Borde en 2 o más", "4dbbb2"],
    ["Discrepancia", "ed6274"],
    ["Propuesta", "ef9442"],
    ["Límite de recorte", "6185bf"],
]


def project(pts, inv):
    return pts @ inv[:3, :3].T + inv[:3, 3]


def inside(q, shape, half):
    """Physical slab coverage, including gaps between slices."""
    depth = np.rint(q[:, 2])
    return (
        (q[:, 0] >= 0)
        & (q[:, 0] <= shape[0] - 1)
        & (q[:, 1] >= 0)
        & (q[:, 1] <= shape[1] - 1)
        & (abs(q[:, 2] - depth) <= half)
        & (depth >= 0)
        & (depth < shape[2])
    )


def view_data(views, info):
    result = {}
    for k, (im, t) in zip(views, local_views(views), strict=True):
        ax = info[k]["orientation"]
        if not info[k]["accepted"] or ax not in ORIENT or not 0 < t <= im.spacing[2] + 1e-4:
            raise ValueError("Invalid plane or overlapping slabs")
        pitch = np.asarray(im.spacing)
        lo, hi = np.percentile(im.data, [1, 99])
        if hi <= lo:
            raise ValueError("Flat volume")
        result[k] = (
            im.data,
            np.linalg.inv(im.affine),
            t / (2 * pitch[2]),
            pitch,
            im.affine[:3, :2] / pitch[:2],
            float(hi) - float(lo),
            ORIENT[ax],
        )
    return result


def profile(view, points, normals):
    data, inv, half, pitch, axes, scale, _ = view
    q = project(points, inv)
    covered = inside(q, data.shape, half)
    unit = normals @ axes
    size = np.linalg.norm(unit, axis=1)
    margin = 3.0 / pitch[:2]
    valid = (
        covered
        & (size >= 0.55)
        & (q[:, :2] >= margin).all(1)
        & (q[:, :2] <= np.array(data.shape[:2]) - 1 - margin).all(1)
    )
    ids = np.flatnonzero(valid)
    found = np.zeros(len(q), bool)
    if len(ids):
        ray = unit[ids] / size[ids, None] / pitch[:2]
        pos = q[ids].copy()
        pos[:, 2] = np.rint(pos[:, 2])

        def read(offset):
            at = pos.copy()
            at[:, :2] += ray * offset
            return map_coordinates(data, at.T, order=1, output=float, prefilter=False)

        a, b, c, d = map(read, (-2.4, -0.8, 0.8, 2.4))
        slope = abs(c - b)
        found[ids] = (slope >= 0.085 * scale) & (slope >= np.maximum(abs(b - a), abs(d - c)))
    return covered, valid, found, np.rint(q[:, 2]).astype(int)


def sample(labels, points):
    data, inv = labels
    q = project(points, inv)
    valid = ((q >= 0) & (q <= np.array(data.shape) - 1)).all(1)
    return map_coordinates(data, q.T, order=0, mode="constant", cval=0), valid


def compare_masks(points, normals, views, masks, label):
    """Require both original T2 slabs at the face. Never promote interpolated masks."""
    issues = np.zeros(len(points), "u1")
    if label is None:
        return issues
    valid = np.ones(len(points), bool)
    for name in ("source", "cross"):
        data, inv, half = views[name][:3]
        valid &= inside(project(points, inv), data.shape, half)
    ids = np.flatnonzero(valid)
    for sign in (-1, 1):
        persistent = np.ones(len(ids), bool)
        both = np.ones(len(ids), bool)
        for offset in (1.6, 2.2):
            probe = points[ids] + normals[ids] * (offset * sign)
            x, ok1 = sample(masks["native"], probe)
            y, ok2 = sample(masks["other"], probe)
            ok = ok1 & ok2
            for name in ("source", "cross"):
                data, inv, half = views[name][:3]
                ok &= inside(project(probe, inv), data.shape, half)
            a, b = x == label, y == label
            persistent &= ok & (a != b)
            both &= ok & (a == b) & (a != (sign < 0))
        issues[ids[persistent]] |= 1
        issues[ids[both]] |= 2
    return issues


def status(cov, hits, issues, inferred, limit):
    s = np.where(cov == 0, 0, 1 + np.minimum(2, BITS[hits])).astype("u1")
    s[issues != 0] = 4
    s[limit] = 6
    s[inferred] = 5
    return s


def flags(key, m, guide, old, limits):
    inferred = np.zeros(len(m.triangles), bool)
    if key not in guide or guide[key]["origin"] == "inferred" or key == "spinal_canal":
        inferred[:] = True
    if key == "sacrum":

        def rows(a):
            return np.ascontiguousarray(a, dtype="f8").view("V24").ravel()

        change = ~np.isin(rows(m.points), rows(old.points))
        inferred = change[m.triangles].sum(1) >= 2
    limit = limits.mask(key, m.points)[m.triangles].sum(1) >= 2
    return inferred, limit


def review(key, m, views, masks, label, flags):
    triangles = m.triangles
    counts = {name: np.zeros((v[0].shape[2], 3), int) for name, v in views.items()}
    result = np.zeros((len(triangles), 4), "u1")
    normals = m.point_normals()
    areas = np.linalg.norm(m.area_vectors(), axis=1)
    if not np.all(areas > 0):
        raise ValueError("Zero-area triangle")
    for start in range(0, len(triangles), 48000):
        block = slice(start, start + 48000)
        f = triangles[block]
        pts = m.points[f].mean(1)
        n = normals[f].mean(1)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        for name, v in views.items():
            cover, valid, hit, plane = profile(v, pts, n)
            for j, mask in enumerate((cover, valid, hit)):
                result[block, j][mask] |= v[-1]
                counts[name][:, j] += np.bincount(plane[mask], minlength=len(counts[name]))
        result[block, 3] = compare_masks(pts, n, views, masks, label)
    cov, valid, hits, disagreement = result.T
    inferred, limit = flags
    color = status(cov, hits, disagreement, inferred, limit)
    encoded = np.column_stack([result, inferred, limit, color]).astype("u1")

    def share(mask):
        return round(float(areas[mask].sum() / areas.sum()), 6)

    rep = {
        "faces": len(triangles),
        "paired": label is not None,
        "coverage": [share(BITS[cov] == i) for i in range(4)],
        "edges": [share(BITS[hits] == i) for i in range(4)],
        "sampled": share(valid != 0),
        "proposal": share(inferred),
        "difference": share(disagreement != 0),
        "mask_split": share((disagreement & 1) != 0),
        "mask_vs_model": share((disagreement & 2) != 0),
        "display": [share(color == i) for i in range(len(PALETTE))],
        "counts": {name: c.tolist() for name, c in counts.items()},
    }
    return encoded, rep


def registered(root, volumes, base, previous):
    table = document(root / "registration.json")["stacks"]
    series = [k for k, v in table.items() if v["accepted"]]
    views = view_data(load_views(root, volumes, series), table)
    cfg = document(previous / "inputs.json")
    if sha256_file(base / "registration.json") != cfg["registration"]:
        raise ValueError("Unknown source predictions")
    receipt = json.loads((base / "registration.json").read_bytes())
    masks = {}
    for name, k in (("native", "source"), ("other", "cross")):
        p = base / (name + ".nii.gz")
        if (
            sha256_file(p) != receipt["inputs"][p.name]
            or receipt["inputs"][k + ".nii.gz"] != table[k]["hash"]
        ):
            raise ValueError("Mismatched masks or scan")
        im = load_nifti(p)
        masks[name] = (im.data, np.linalg.inv(im.affine) @ np.asarray(table[k]["matrix"]))
    return views, masks, table


def indices(root):
    labels = {}
    for r in document(root / "structures.json")["structures"]:
        if r["label"] > OFFSET:
            label = r["label"] - OFFSET
            if CLASSES.get(label) != r["key"]:
                raise ValueError("Unmapped spinal class")
            labels[r["key"]] = label
    return labels


def run(root, prior, previous, volumes, base, out):
    receipt = verify(root, prior, previous)
    guide = document(previous / "guide.json")
    parts = surfaces(previous / "gold.npz")
    patches = surfaces(previous / "local.npz")
    if parts.keys() != guide["parts"].keys() or parts.keys() & patches.keys():
        raise ValueError("Inventory mismatch")
    views, masks, table = registered(root, volumes, base, previous)
    labels = indices(root)
    if not labels.keys() <= parts.keys():
        raise ValueError("Absent spinal mesh")
    limits = Limits(guide["cards"], {k: (m.points, m.triangles) for k, m in parts.items()})
    old = surfaces(previous / "parent.npz")["sacrum"]
    for name in ("gold.npz", "local.npz", "guide.json", "inputs.json"):
        if (
            copy_checked(previous / name, out / ("parent.npz" if name == "gold.npz" else name))
            != receipt["files"][name]
        ):
            raise ValueError("Previous files changed")
    results = {}
    codes = {}
    for k, m in (parts | patches).items():
        extra = flags(k, m, guide["parts"], old, limits)
        codes[k], results[k] = review(k, m, views, masks, labels.get(k), extra)
        print(k, results[k]["display"], flush=True)
    with (out / "flags.npz").open("xb") as f:
        np.savez_compressed(f, **codes)
    put(
        out / "audit.json",
        {
            "parent": sealed(previous / "release05.json"),
            "flags": write_sidecar(out / "flags.npz"),
            "geometry": sealed(out / "parent.npz"),
            "signals": sealed(out / "local.npz"),
            "palette": PALETTE,
            "series": {
                k: {
                    "accepted": v["accepted"],
                    "axis": v["orientation"],
                    "sequence": v["seq"],
                    "hash": v["hash"],
                }
                for k, v in table.items()
            },
            "label_ids": labels,
            "results": results,
        },
    )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
