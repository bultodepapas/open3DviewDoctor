"""Unlabelled T2 contrast on individual native sections of a local GOLD reference.

A repeatable artefact can pass. These loops trace a local intensity level only.
Neither adjacency nor a second contrast establishes identity or continuity.
"""

import os
import sys
from itertools import pairwise
from pathlib import Path

import numpy as np
from reference import LAB, document, load_views, put, sealed, surfaces
from scipy import ndimage as ndi

from trasluz.core.volume import Volume
from trasluz.simulate.section import Plane

sys.path.insert(0, str(LAB))
from v5 import roots

sys.path.pop(0)

AXIAL = ("ax3", "ax4", "ax5")
LOOP_MARGIN_MM = 0.5
MAX_RADIUS_MM = 2.4


def trace(data, inside, at, level):
    """March a single 4-connected low component. Reject open, saddle and holed cuts."""
    low = data < level
    labels, _ = ndi.label(low)
    label = labels[tuple(at)]
    if not label:
        return None
    core = labels == label
    if core.sum() < 2 or core[[0, -1]].any() or core[:, [0, -1]].any() or not inside[core].all():
        return None
    # In every boundary cell interpolate the two crossed native pixel edges.
    # Use integer edge IDs so closure never depends on floating point rounding.
    cells = core[:-1, :-1].astype(int) + core[1:, :-1] + core[1:, 1:] + core[:-1, 1:]
    edges, links = {}, {}
    for i, j in np.argwhere((cells > 0) & (cells < 4)):
        corners = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1), (i, j)]
        if not all(inside[p] and low[p] == core[p] for p in corners):
            return None
        cross = []
        for a, b in pairwise(corners):
            if core[a] == core[b]:
                continue
            key = tuple(sorted((a, b)))
            f = (level - data[a]) / (data[b] - data[a])
            edges[key] = a + f * (np.array(b) - a)
            cross.append(key)
        if len(cross) != 2:
            return None
        a, b = cross
        links.setdefault(a, []).append(b)
        links.setdefault(b, []).append(a)
    first = next(iter(edges))
    path = [first]
    prev, cur = first, links[first][0]
    while cur != first:
        path.append(cur)
        a, b = links[cur]
        prev, cur = cur, (b if a == prev else a)
    if len(path) != len(edges):
        return None
    return np.array([edges[key] for key in path])


def sample(data, ij, pitch):
    """Bilinear in-plane samples only, in the original signal units."""
    coords = np.vstack([ij, ij + roots.RING / pitch])
    values = ndi.map_coordinates(data, coords.T, order=1, output=float, cval=np.nan)
    return values[0], np.median(values[1:])


def section(data, interior, pitch, point, seeds, fraction=0.5):
    ij = np.array([point["x"], point["y"]])
    center, ring = sample(data, ij, pitch)
    if not ring > center:
        return None
    halo = np.ceil(MAX_RADIUS_MM / pitch).astype(int) + 1
    start = np.maximum(0, ij - halo)
    crop = tuple(map(slice, start, ij + halo + 1))
    patch = data[crop].astype(float)
    # Break exact ties on quantised data without inventing a closing segment.
    level = center + fraction * (ring - center)
    if (patch == level).any():
        level += (ring - center) * 1e-7
    line = trace(patch, interior[crop], ij - start, level)
    if line is None:
        return None
    line += start
    if np.linalg.norm((line - ij) * pitch, axis=1).max() > MAX_RADIUS_MM:
        return None
    # Reject merged spots, including a second stable seed in the same basin.
    local = seeds[crop]
    labels, _ = ndi.label(patch < level)
    if local[labels == labels[tuple(ij - start)]].sum() != 1:
        return None
    return {
        "ij": ij.tolist(),
        "fraction": fraction,
        "level": float(level),
        "ring": float(ring),
        "center": float(center),
        "contrast": point["contrast"],
        "repeats": point["repeats"],
        "neighbors": [],
        "line": line,
    }


def native(view):
    """Permute axes only, matching the row, column, slice convention of plane_of."""
    if (
        view.direction != "axial"
        or not view.thickness_mm
        or not np.isfinite(view.thickness_mm)
        or view.thickness_mm <= 0
        or not np.isfinite(view.image.data).all()
    ):
        raise ValueError("Expected a finite axial stack with known thickness")
    order = [a for a in range(3) if a != view.axis] + [view.axis]
    return Volume(view.image.data.transpose(order), view.image.affine[:, [*order, 3]])


def second(xyz, other, cards):
    """Audit the same position on the nearest T1 plane only within its acquired slab."""
    if other is None:
        return None
    view, reg, image = other
    q = image.patient_to_index(reg[:3, :3] @ xyz + reg[:3, 3])
    k = int(np.rint(q[2]))
    if not 0 <= k < image.shape[2] or abs(k - q[2]) * view.interval_mm > view.thickness / 2:
        return None
    center, ring = sample(image.data[..., k], q[:2], image.spacing[:2])
    if not np.isfinite([center, ring]).all():
        return None
    return {
        "card": cards[view.id, k + 1][0],
        "ij": q[:2].tolist(),
        "center": float(center),
        "ring": float(ring),
        "ring_minus_center": float(ring - center),
    }


FRACTIONS = (0.20, 0.30, 0.40, 0.50)


def persistent(data, inside, pitch, p, seeds):
    """Require two consecutive closed levels before displaying a signal core."""
    previous = None
    accepted = None
    checks = []
    for value in FRACTIONS:
        loop = section(data, inside, pitch, p, seeds, value)
        if loop is not None:
            checks.append(value)
            if previous is not None:
                accepted = loop
        previous = loop
    if accepted is not None:
        accepted["closed_levels"] = checks
    return accepted


def stack(mesh, view, reg, cards, other, multilevel=False):
    image = native(view)
    pitch = np.asarray(image.spacing[:2])
    mask = roots.project(mesh, image, reg, 0, sigma_mm=0) > 0.5
    mask &= roots.project(mesh, image, reg, view.thickness, sigma_mm=0) >= roots.MIN_OCCUPANCY
    rows, spots = [], []
    for k in range(image.shape[2]):
        data, region = image.data[..., k], mask[..., k]
        row = roots.plane(data, region, pitch, k)
        points = row.pop("points")
        row.pop("eligible_mm2")
        card, _ = cards[view.id, k + 1]
        group = []
        if points:
            dist = ndi.distance_transform_edt(np.pad(region, 1), sampling=pitch)[1:-1, 1:-1]
            inside = dist >= LOOP_MARGIN_MM + np.linalg.norm(pitch) / 2
            seeds = np.zeros_like(region)
            for p in points:
                seeds[p["x"], p["y"]] = True
            for p in points:
                pick = persistent if multilevel else section
                if loop := pick(data, inside, pitch, p, seeds):
                    group.append(loop)
        rows.append(dict(row, card=card, closed=len(group), retained=0, t1_sampled=0))
        spots.append(group)

    adjacent = (
        len(rows) > 1
        and view.interval_mm <= roots.MAX_STEP_MM + 1e-5
        and view.interval_mm - view.thickness <= roots.MAX_GAP_MM + 1e-5
    )
    if adjacent:
        for k, (a, b) in enumerate(pairwise(spots)):
            ij = [[p["ij"] for p in group] for group in (a, b)]
            for i, j in roots.support(*ij, pitch, roots.NEIGHBOR_RADIUS_MM):
                a[i]["neighbors"].append(rows[k + 1]["card"])
                b[j]["neighbors"].append(rows[k]["card"])

    items = []
    for k, group in enumerate(spots):
        card, mat = cards[view.id, k + 1]
        plane = Plane(image.data[..., k], mat, view.thickness)
        for p in group:
            if not p["neighbors"]:
                continue
            xyz = plane.place(p.pop("line"))
            audit = second(plane.place([p["ij"]])[0], other, cards)
            rows[k]["retained"] += 1
            rows[k]["t1_sampled"] += int(audit is not None)
            items.append(
                dict(p, card=card, series=view.id, slice=k + 1, xyz=xyz.tolist(), t1=audit)
            )
    return {"adjacency_available": adjacent, "slices": rows, "counts": counts(rows)}, items


def counts(rows):
    return {
        name: sum(row[name] for row in rows)
        for name in ("raw", "stable", "closed", "retained", "t1_sampled")
    }


def run(out: Path, volumes: Path, multilevel=False):
    files = ("gold.npz", "choice.json", "guide.json", "registration.json", "cards.json")
    inputs = {name: sealed(out / name) for name in files}
    if document(out / "choice.json")["assembly"] != inputs["gold.npz"]:
        raise ValueError("Mismatched assembly")
    mesh = surfaces(out / "gold.npz")["spinal_canal"]
    guide = document(out / "guide.json")
    accepted = [c for c in document(out / "cards.json") if c["accepted"]]
    if guide["cards"] != accepted:
        raise ValueError("Guide card order mismatch")
    cards = {
        (c["series"], c["slice"]): (i, np.asarray(c["matrix"], float))
        for i, c in enumerate(accepted, 1)
    }
    if len(cards) != len(accepted):
        raise ValueError("Duplicate registered plane")
    info = document(out / "registration.json")["stacks"]
    paired = {k: "fit" + k[-1] for k in AXIAL if info.get(k, {}).get("accepted") is True}
    keys = list(paired) + [k for k in paired.values() if info.get(k, {}).get("accepted") is True]
    views = load_views(out, volumes, keys)
    for k, (v, _) in views.items():
        if str(v.sequence).upper() != ("T2" if k in AXIAL else "T1"):
            raise ValueError("Unexpected axial contrast")
        inputs[k + ".nii.gz"] = info[k]["hash"]
    series, items = {}, []
    for k, t1 in paired.items():
        other = (*views[t1], native(views[t1][0])) if t1 in views else None
        series[k], found = stack(mesh, *views[k], cards, other, multilevel)
        items.extend(found)
    result = {
        "kind": "unlabelled_native_t2_isocontours",
        "scope": "Repeated image contrast only. Artefacts can persist. T1 is audit only.",
        "inputs": inputs,
        "parameters": {
            "fractions": FRACTIONS if multilevel else [0.5],
            "profiles": roots.PROFILES,
            "scales_mm": roots.SCALES,
            "ring_offsets_mm": roots.RING.tolist(),
            "min_occupancy": roots.MIN_OCCUPANCY,
            "center_margin_mm": roots.MARGIN_MM,
            "loop_margin_mm": LOOP_MARGIN_MM,
            "max_radius_mm": MAX_RADIUS_MM,
            "trial_radius_mm": roots.TRIAL_RADIUS_MM,
            "neighbor_radius_mm": roots.NEIGHBOR_RADIUS_MM,
            "max_step_mm": roots.MAX_STEP_MM,
            "max_gap_mm": roots.MAX_GAP_MM,
        },
        "series": series,
        "counts": counts([s["counts"] for s in series.values()]),
        "items": items,
    }
    put(out / "marks.json", result)
    return result


if __name__ == "__main__":
    os.umask(0o077)
    run(*map(Path, sys.argv[1:3]), multilevel=sys.argv[3:] == ["--persistent"])
