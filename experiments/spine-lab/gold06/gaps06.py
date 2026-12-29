"""Search empty space as well as existing surfaces in the common prediction field."""

import sys
from pathlib import Path

import numpy as np
from evidence06 import CLASSES, document, inside, project, put, registered, sample, sealed, surfaces
from scipy import ndimage as ndi

from trasluz.core.volume import Volume
from trasluz.mesh.voxelise import revoxelise


def locations(a, b, mesh, visible, pitch, margin=2.0):
    """A flag is a question about this representation. It cannot confirm a missing part."""

    def apart(mask):
        if not mask.any():
            return np.ones(mask.shape, bool)
        return ndi.distance_transform_edt(~mask, sampling=pitch) > margin

    away = apart(mesh) & visible
    return {
        "both": a & b & away,
        "coronal": b & apart(a) & away,
        "sagittal": a & apart(b) & away,
        "model": mesh & apart(a | b) & visible,
    }


def components(active, frame, minimum=12):
    labels, count = ndi.label(active, structure=ndi.generate_binary_structure(3, 2))
    if not count:
        return []
    sizes = np.bincount(labels.ravel())
    groups = []
    for num, bounds in enumerate(ndi.find_objects(labels), 1):
        if sizes[num] < minimum:
            continue
        xyz = np.argwhere(labels[bounds] == num) + [s.start for s in bounds]
        mid = np.median(xyz, axis=0)
        q = xyz[np.linalg.norm(xyz - mid, axis=1).argmin()]
        groups.append(
            {"points": int(sizes[num]), "at": project(q[None, :], frame)[0].round(5).tolist()}
        )
    return sorted(groups, key=lambda r: -r["points"])


def compare(m, a, b, shared, grid, prior=None, focus=None):
    # Crop to all three sets, avoiding an assumed common bounding box.
    lo = np.array(grid.shape)
    hi = np.zeros(3, int)
    for mask in (a, b):
        q = np.argwhere(mask)
        if len(q):
            lo = np.minimum(lo, q.min(0))
            hi = np.maximum(hi, q.max(0))
    pts = project(m.points, np.linalg.inv(grid.affine))
    lo = np.maximum(0, np.minimum(lo, np.floor(pts.min(0)).astype(int)) - 4)
    hi = np.minimum(grid.shape, np.maximum(hi, np.ceil(pts.max(0)).astype(int)) + 5)
    index = tuple(slice(i, j) for i, j in zip(lo, hi, strict=True))
    frame = grid.affine.copy()
    frame[:3, 3] += frame[:3, :3] @ lo
    box = Volume(np.zeros(tuple(hi - lo), bool), frame)
    target = revoxelise(m, box)
    a, b, shared = a[index], b[index], shared[index]
    flags = locations(a, b, target, shared, grid.spacing)

    def counts(masks):
        return {k: int(v.sum()) for k, v in masks.items()}

    def dice(x, y):
        total = int(((x.astype("i") + y) * shared).sum())
        return round(float(2 * (x & y & shared).sum() / total), 5) if total else None

    report = {
        "sample_counts": counts(flags),
        "groups": {k: components(v, frame) for k, v in flags.items()},
        "sag_cor": dice(a, b),
        "sag_mesh": dice(a, target),
        "cor_mesh": dice(b, target),
    }
    if prior is not None:
        before = revoxelise(prior, box)
        q = np.argwhere((a | b | target | before) & shared)
        xyz = project(q, frame)
        idx = tuple(q[np.linalg.norm((xyz - focus[0]) / focus[1], axis=1) <= 1].T)
        # The selection already used the same masks. Agreement is retrospective.
        report["comparison"] = {
            name: {
                "samples": len(idx[0]),
                "coronal_only_unrepresented": int((b & ~a & ~mesh)[idx].sum()),
                "outside_both": int((mesh & ~b & ~a)[idx].sum()),
            }
            for name, mesh in [("04", before), ("05", target)]
        }
    return report


def run(root, prior, previous, volumes, base, out, final=False):
    cfg = document(out / "inputs.json")
    audit = document(out / "audit.json")
    if audit["parent"] != sealed(previous / "release05.json") or audit["geometry"] != sealed(
        out / "parent.npz"
    ):
        raise ValueError("Other edition")
    views, masks, _ = registered(root, volumes, base, previous)
    a, inv = masks["native"]
    grid = Volume(a, np.linalg.inv(inv))
    b = np.zeros(a.size, "i2")
    visible = np.zeros(a.size, bool)
    for start in range(0, a.size, 200000):
        ran = np.arange(start, min(a.size, start + 200000))
        q = project(np.stack(np.unravel_index(ran, a.shape), axis=1), grid.affine)
        vals, valid = sample(masks["other"], q)
        for name in ("source", "cross"):
            data, to_image, half = views[name][:3]
            valid &= inside(project(q, to_image), data.shape, half)
        b[ran] = vals
        visible[ran] = valid
    b = b.reshape(a.shape)
    visible = visible.reshape(a.shape)
    source = "gold.npz" if final else "parent.npz"
    meshes = surfaces(out / source)
    old = surfaces(previous / "parent.npz")["sacrum"]
    reports = {}
    for key, label in audit["label_ids"].items():
        extra = (
            (old, (np.asarray(cfg["focus"]), np.asarray(cfg["request"]["radii"])))
            if key == "sacrum"
            else ()
        )
        row = compare(meshes[key], a == label, b == label, visible, grid, *extra)
        if final and "comparison" in row:
            row["comparison"]["06"] = row["comparison"].pop("05")
        reports[key] = row
        print(key, row["sag_cor"], row["sample_counts"], flush=True)
    known = set(audit["label_ids"].values()) | {0}
    names = {int(x) for mask, _ in masks.values() for x in np.unique(mask)}
    extra = [
        {
            "label": x,
            "class": CLASSES.get(x),
            "common": int((((a == x) | (b == x)) & visible).sum()),
        }
        for x in sorted(names - known)
    ]
    result = {"audit": sealed(out / "audit.json"), "reports": reports, "unmatched": extra}
    if final:
        result["geometry"] = sealed(out / source)
        result["markers"] = [
            {"index": i + 1, **r}
            for i, r in enumerate(
                {"key": k, "kind": kind, **c}
                for k, row in reports.items()
                for kind, groups in row["groups"].items()
                for c in groups
            )
        ]
        put(out / "markers.json", result)
    else:
        put(out / "gaps.json", result)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:7]), final=sys.argv[7:] == ["final"])
