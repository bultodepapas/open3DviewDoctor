"""Rebuild and freeze a private, illustrative assembly before opening audit-only views."""

import argparse
import os
import sys
from pathlib import Path

import numpy as np
from elastic import BOUND, Slab, preserve_faces, refine, trim
from inputs import FIT, LAB, exported_precision, initial, read_inputs, registered
from scipy.spatial import cKDTree

sys.path.insert(0, str(LAB / "gold07"))
from check07 import check_preserved_edit
from contacts14 import audit, review_depths
from reference import document, put, save, sealed

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.structures import State, Tier
from trasluz.export.glb import GlbStructure, read_glb, write_glb
from trasluz.mesh import TriangleMesh
from trasluz.mesh.contact import self_crossings
from trasluz.mesh.distance import distance_to_surface
from trasluz.verify.roundtrip import check_roundtrip


def locks(mesh, others, labels, label):
    """Protect seams, contacts, field boundaries and nearby unmodelled labels."""
    pts, tri = mesh.points, mesh.triangles
    q = labels.patient_to_index(pts)
    fixed = ((q < 1) | (q > np.array(labels.shape) - 2)).any(1)
    _, ids, n = np.unique(pts, axis=0, return_inverse=True, return_counts=True)
    repeated = n[ids.ravel()] > 1
    fixed[tri[repeated[tri].any(1)]] = True
    fixed[tri[self_crossings(mesh, tolerance_mm=1e-6).ravel()]] = True
    for neighbour in others:
        lo, hi = neighbour.points.min(0) - 2, neighbour.points.max(0) + 2
        near = np.flatnonzero(((pts > lo) & (pts < hi)).all(1))
        if len(near):
            fixed[near] |= distance_to_surface(pts[near], neighbour) < 1.85
    # Additional prediction classes need no display geometry to block an edit.
    lo = np.maximum(0, np.floor(q.min(0)).astype(int) - 4)
    hi = np.minimum(labels.shape, np.ceil(q.max(0)).astype(int) + 5)
    crop = labels.data[tuple(map(slice, lo, hi))]
    rivals = np.argwhere((crop != 0) & (crop != label))
    if len(rivals):
        tree = cKDTree(labels.index_to_patient(rivals + lo))
        fixed |= tree.query(pts, distance_upper_bound=2.15)[0] < 2.15
    return fixed


def validate(parts):
    report = review_depths(parts, audit(parts, set()))
    if not report["passed"]:
        raise ValueError("Unresolved contacts or invalid surface")
    return report


def select(mesh, motion, allowed, labels, item):
    """Damp a whole component on a failed check. Never override a hard gate."""
    rejected = []
    for factor in (1, 0.5, 0.25, 0):
        proposed = TriangleMesh(mesh.points + factor * motion, mesh.triangles)
        candidate = exported_precision(proposed)
        try:
            check = check_preserved_edit(mesh, candidate, allowed, BOUND)
        except ValueError as exc:
            rejected.append([factor, str(exc)])
            continue
        gate = check_roundtrip(candidate, labels, item.label, item.key)
        if gate.passed:
            return candidate, {
                "factor": factor,
                "rejected": rejected,
                "edit": check,
                "gates": [g.model_dump(mode="json") for g in gate.gates],
            }
        rejected.append([factor, [g.check for g in gate.gates if g.stops_pipeline]])
    raise ValueError("Failed roundtrip or topology, including the unedited surface")


def glb(path, table, parts, clipped, source):
    items = [
        GlbStructure(s, parts[s.key], Tier.D, State.CARE, partial=clipped[s.key])
        for s in table.structures
    ]
    extras = {"source_sha256": source, "illustration": True, "measured": False}
    if write_glb(items, path, asset_extras=extras):
        raise ValueError("Incomplete export")
    write_sidecar(path)
    nodes, meta = read_glb(path)
    if nodes.keys() != parts.keys() or any(meta.get(k) != v for k, v in extras.items()):
        raise ValueError("Unmatched GLB")
    for k, m in parts.items():
        node = nodes[k]
        if (
            not np.array_equal(gltf_m_to_lps_mm(node.points), m.points)
            or not np.array_equal(node.triangles, m.triangles)
            or node.extras["tier"] != Tier.D.value
            or node.extras["state"] != State.CARE.value
            or bool(node.extras["partial"]) != clipped[k]
        ):
            raise ValueError("GLB changed a verified surface")
    return sealed(path)


def build(manifest, volumes, base, out, finish):
    private = LAB.parents[1] / "data" / "spine-lab"
    if (
        private.is_symlink()
        or private.parent.is_symlink()
        or not out.resolve().is_relative_to(private)
    ):
        raise ValueError("Use a new private lab directory")
    out.mkdir(mode=0o700)
    code = {
        name: sha256_file(Path(__file__).with_name(name))
        for name in ("reconstruct.py", "inputs.py", "elastic.py")
    }
    labels, table, source = read_inputs(manifest, base)
    raw, local = registered(manifest, volumes, FIT)
    if len({sealed(volumes / (k + ".nii.gz")) for k in raw}) != len(raw):
        raise ValueError("Repeated acquisition")
    if not np.allclose(labels.spacing, 1, atol=0.03):
        raise ValueError("Expected 1 mm prediction lattice")
    views = [Slab.prepare(image, t) for image, t in local.values()]
    before, clipped = initial(labels, table)
    guide = document(manifest.parent / "guide.json")["parts"]
    clipped = {k: bool(flag or guide[k]["clipped"]) for k, flag in clipped.items()}
    contacts = validate(before)
    print("Verified starting mesh", flush=True)
    decisions, after, fields = {}, {}, {}
    for i, item in enumerate(table.structures):
        k = item.key
        mesh = before[k]
        if not check_roundtrip(mesh, labels, item.label, k).passed:
            raise ValueError("Starting display fails roundtrip")
        protected = locks(mesh, [m for name, m in before.items() if k != name], labels, item.label)
        motion, allowed, votes = refine(mesh, views, protected)
        finish_motion = trim(mesh, motion, allowed, strength=finish)
        final = preserve_faces(mesh, finish_motion)
        candidate, verdict = select(mesh, final, allowed, labels, item)
        after[k] = candidate
        decisions[k] = dict(clipped=bool(clipped[k]), **verdict)
        fields[k + "__protected"] = protected
        fields[k + "__allowed"] = allowed
        fields[k + "__shell"] = motion
        fields[k + "__trim"] = finish_motion
        fields[k + "__votes"] = np.stack([(v.shift, v.weight) for v in votes])
        print("Checked part", i + 1, flush=True)
    verified = validate(after)
    with (out / "fields.npz").open("xb") as f:
        np.savez_compressed(f, **fields)
    files = {
        "fields.npz": write_sidecar(out / "fields.npz"),
        "before.npz": save(out / "before.npz", before),
        "after.npz": save(out / "after.npz", after),
        "before.glb": glb(out / "before.glb", table, before, clipped, source["source"]),
        "model.glb": glb(out / "model.glb", table, after, clipped, source["source"]),
    }
    put(
        out / "frozen.json",
        {
            "inputs": source,
            "code": code,
            "files": files,
            "decisions": decisions,
            "finish": finish,
            "starting_contacts": contacts,
            "final_contacts": verified,
        },
    )
    print("Frozen and checked", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "volumes", "base", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--finish", type=float, choices=[0, 0.5, 1], default=0.5)
    args = parser.parse_args()
    build(**vars(args))
