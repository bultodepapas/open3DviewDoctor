"""Bounded display-only repair. Never change a voxel, triangle or shared vertex."""

import sys

import numpy as np
from canonical import copy_checked, document, folder, put, save, sealed, states
from scipy.sparse import csr_matrix
from scipy.spatial import cKDTree

from trasluz.mesh import TriangleMesh, mesh_stats
from trasluz.mesh.contact import TOLERANCE_MM, self_crossings

FINE = 1e-6
LIMIT = 0.43


def neighbours(m):
    t = m.triangles
    n = len(m.points)
    g = csr_matrix((np.ones(t.size), (t.ravel(), np.roll(t, 1, axis=1).ravel())), shape=(n, n))
    return g.multiply(1 / np.maximum(g.sum(axis=1), 1)).tocsr()


def issues(m, ids=None):
    """Use both checks. The finer one also detects short transverse intersections."""
    if ids is None:
        ids = np.arange(len(m.triangles))
        if len(ids) > 160000:
            # Every straddling face belongs to both neighbouring bins.
            h = m.points[m.triangles, 2]
            lo, hi = h.min(axis=1), h.max(axis=1)
            batches = [
                issues(m, np.flatnonzero((lo <= z + 20) & (hi >= z)))
                for z in np.arange(lo.min(), hi.max() + 1e-6, 20)
                if np.any((lo <= z + 20) & (hi >= z))
            ]
            return np.unique(np.vstack(batches), axis=0)
    sub = TriangleMesh(m.points, m.triangles[ids])
    return np.unique(
        ids[np.vstack([self_crossings(sub, tolerance_mm=t) for t in (TOLERANCE_MM, FINE)])], axis=0
    )


def relax(m, hits, locked, limit=LIMIT):
    if not len(hits):
        return m
    if not (0 < limit <= LIMIT):
        raise ValueError("Invalid correction limit")
    g = neighbours(m)
    t = m.triangles
    x = m.points.copy()
    original = np.unique(t[hits])
    xyz = x[t]
    centres = xyz.mean(1)
    reach = np.linalg.norm(xyz - centres[:, None, :], axis=2).max()
    # Restrict iterations to a small patch. Check the complete output again below.
    tree = cKDTree(centres)
    duplicates = cKDTree(x)
    for padding, budget in (
        (0, min(0.30, limit)),
        (1, min(0.30, limit)),
        (2, min(0.30, limit)),
        (1, limit),
        (2, limit),
    ):
        mask = np.zeros(len(x), bool)
        mask[np.concatenate(duplicates.query_ball_point(m.points[original], 0.00001))] = True
        for _ in range(padding):
            mask |= (g @ mask) > 0
        mask &= ~locked
        ids = np.flatnonzero(mask)
        if not len(ids):
            continue
        window = np.unique(
            np.concatenate(tree.query_ball_point(m.points[ids], 2 * (reach + limit)))
        )
        x = m.points.copy()
        for n in range(24):
            step = x[ids] + 0.33 * (g[ids] @ x - x[ids]) - m.points[ids]
            x[ids] = m.points[ids] + step * np.minimum(
                1, budget / np.maximum(np.linalg.norm(step, axis=1, keepdims=True), 1e-12)
            )
            candidate = TriangleMesh(x, t)
            unresolved = issues(candidate, window)
            if not len(unresolved):
                return candidate
            mask.fill(False)
            mask[
                np.concatenate(
                    duplicates.query_ball_point(m.points[np.unique(t[unresolved])], 0.00001)
                )
            ] = True
            for _ in range(padding):
                mask |= (g @ mask) > 0
            ids = np.flatnonzero(mask & ~locked)
            if not len(ids):
                break

    raise ValueError("Bounded local repair failed")


def change(m, new, locked):
    if not np.array_equal(m.triangles, new.triangles) or not np.array_equal(
        m.points[locked], new.points[locked]
    ):
        raise ValueError("Topology or shared boundary changed")
    motion = np.linalg.norm(m.points - new.points, axis=1)
    before, after = mesh_stats(m), mesh_stats(new)
    relative = after.signed_volume_mm3 / before.signed_volume_mm3 - 1
    if (
        not np.isfinite(motion).all()
        or motion.max() > LIMIT + 1e-9
        or not after.watertight
        or not np.isfinite(relative)
        or abs(relative) > 0.001
    ):
        raise ValueError("Display repair outside budget")
    return {
        "moved_vertices": int(np.sum(motion > 0)),
        "max_mm": float(motion.max()),
        "locked": int(locked.sum()),
        "relative_mesh_volume_change": float(relative),
    }


def repair(base, out):
    guide, (main, _, _) = states(base)
    lineage = document(base / "lineage.json")
    report = document(base / "contacts.json")
    if report["inputs"]["assembly.npz"] != sealed(base / "assembly.npz"):
        raise ValueError("Stale audit")
    names = list(lineage["parts"])
    z = np.concatenate([main[k].points for k in names])
    owners = np.repeat(np.arange(len(names)), [len(main[k].points) for k in names])
    pairs = cKDTree(z).query_pairs(FINE, output_type="ndarray")
    shared = np.zeros(len(z), bool)
    shared[pairs[owners[pairs[:, 0]] != owners[pairs[:, 1]]]] = True
    offset = 0
    changes = {}
    for key in names:
        m = main[key]
        locked = shared[offset : offset + len(m.points)]
        offset += len(m.points)
        defects = issues(m)
        if not len(defects):
            continue
        new = relax(m, defects, locked)
        if len(issues(new)):
            raise ValueError("Residual self-intersection " + key)
        changes[key] = dict(pairs_before=len(defects), **change(m, new, locked))
        print(key, changes[key], flush=True)
        main[key] = new
        guide["parts"][key].update(
            origin="display_repair",
            tier="D",
            state="check_with_care",
            scope="Main · Reparación local solo para visualización",
        )
    if not changes:
        raise ValueError("No repair required")
    out.mkdir(mode=0o700)
    names = [
        "alternate.npz",
        "envelope.npz",
        "labels.nii.gz",
        "structures.json",
        "cards.json",
        "volumes.json",
        "registration.json",
        *[c["file"] for c in document(base / "cards.json")],
        *[c["file"] for c in document(base / "volumes.json").values()],
    ]
    for name in names:
        copy_checked(base / name, out / name)
    lineage["display_repairs"] = changes
    lineage["original_assembly"] = sealed(base / "assembly.npz")
    lineage["initial_audit"] = sealed(base / "contacts.json")
    guide["inputs"]["lineage.json"] = put(out / "lineage.json", lineage)
    guide["assembly"] = guide["inputs"]["assembly.npz"] = save(out / "assembly.npz", main)
    put(out / "guide.json", guide)


if __name__ == "__main__":
    repair(folder(sys.argv[1]), folder(sys.argv[2]))
