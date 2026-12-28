"""Cross-plane vertebral refinements on an immutable reference mesh.

Use the main pipeline's spine label transfer and balanced in-plane outline
refinement. Sample those targets at the original V6 tangent-plane intersections.
They are fit observations, never independent scores. All lengths are LPS mm.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import ndimage as nd
from scipy.spatial import cKDTree

from trasluz.core.hashing import sha256_file, verify_sidecar, write_sidecar
from trasluz.core.volume import Volume, load_nifti
from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface
from trasluz.prepare.refine import EDGE_FOUND, outline_field
from trasluz.segment.spine import names_of, to_grid

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB), str(LAB / "v4"), str(LAB / "v6")]
from round3_fit import geometry, input_view
from stage6 import write
from support_map import geometry as intersect_tangent
from surface import adjacency, group, read

LIMITS = {"contour": 0.16, "consensus": 0.12, "residual": 0.10}
MODEL_MM = 1.0
MAX_PAIR_DIFFERENCE_MM = 0.45


@dataclass
class View:
    image: Volume
    pose: np.ndarray
    labels: np.ndarray
    boxes: dict


def load_view(base, reg, name, mask):
    image, pose = input_view(base, reg, name)
    path = base / mask
    if sha256_file(path) != reg["inputs"][mask]:
        raise ValueError("Unverified label map")
    native = load_nifti(path)
    if not np.allclose(native.spacing, MODEL_MM, atol=1e-4):
        raise ValueError("Expected native isotropic spine model grid")
    if max(image.spacing[:2]) >= 0.95 * MODEL_MM or image.spacing[2] <= MODEL_MM:
        raise ValueError("Expected two fine in-plane axes and a thick slice axis")
    names = names_of(set(np.unique(native.data)))
    labels = to_grid(native, image)
    boxes = {
        names[i]: (i, box) for i, box in enumerate(nd.find_objects(labels), 1) if box is not None
    }
    return View(image, pose, labels, boxes)


def sample(field, xyz):
    return nd.map_coordinates(field, xyz.T, order=1, mode="constant", cval=np.nan).astype(float)


@dataclass
class Trace:
    ids: np.ndarray
    field: np.ndarray
    xy: np.ndarray
    ray: np.ndarray
    before: np.ndarray
    target: np.ndarray
    residual: np.ndarray
    weight: np.ndarray

    def mismatch(self, movement):
        """Absolute in-plane error on fixed local profiles after a normal displacement."""
        return abs(sample(self.field, self.xy + movement[self.ids, None] * self.ray))


def observe(view, name, mesh, normals):
    """Use the nearest acquired plane only. Require a resolved edge and a facing outline."""
    if name not in view.boxes:
        return None
    image = view.image
    ids, k, xy, direction, projection, _ = intersect_tangent(image, view.pose, mesh.points, normals)
    if not len(ids):
        return None
    pitch = np.asarray(image.spacing)
    code, box = view.boxes[name]
    pad = np.ceil([6 / pitch[0], 6 / pitch[1], 0]).astype(int)
    lo = np.maximum([s.start for s in box] - pad, 0)
    hi = np.minimum([s.stop for s in box] + pad, image.shape)
    crop = tuple(slice(a, b) for a, b in zip(lo, hi, strict=True))
    xyz = np.column_stack((xy, k)) - lo
    result = outline_field(image.data[crop], view.labels[crop] == code, pitch, model_mm=MODEL_MM)
    if not len(result.nodes):
        return None
    # A 1 mm movement normal to the mesh advances the intersection by 1/g mm.
    ray = np.column_stack((direction / pitch[:2] / projection[:, None], np.zeros(len(ids))))
    field = result.distance
    d = sample(field, xyz)
    start = sample(result.start, xyz)
    slope = (sample(field, xyz - 0.25 * ray) - sample(field, xyz + 0.25 * ray)) / 0.50
    # Match the pipeline's edge detector to the same plane. A node on an adjacent
    # plane is farther away than the search radius. Exclude low-strength nodes.
    nodes = np.column_stack(np.unravel_index(result.nodes, field.shape))
    proximity, nearest = cKDTree(nodes * pitch).query(xyz * pitch)
    edge = result.edge[nearest]
    keep = (
        (proximity <= 0.95)
        & (edge >= EDGE_FOUND)
        & (abs(start) <= 0.95)
        & (abs(d) <= 1.15)
        & (slope > 0.40)
        & (slope < 2.0)
    )
    if not keep.any():
        return None
    weight = projection**2 * np.clip(edge / 2, 0.25, 1.0) * np.exp(-0.5 * (proximity / 0.65) ** 2)
    return Trace(
        ids[keep],
        field,
        xyz[keep],
        ray[keep],
        abs(d[keep]),
        d[keep] / slope[keep],
        (d[keep] - start[keep]) / slope[keep],
        weight[keep],
    )


def clearance(meshes, key):
    """Damp motion near another core mesh. Batch collision checks still apply."""
    points = meshes[key].points
    room = np.full(len(points), 2.0)
    for other, mesh in meshes.items():
        if key == other:
            continue
        close = (
            (points > mesh.points.min(axis=0) - 2) & (points < mesh.points.max(axis=0) + 2)
        ).all(1)
        if close.any():
            room[close] = np.minimum(room[close], distance_to_surface(points[close], mesh))
    return np.clip((room - 0.35) / 0.80, 0.0, 1.0)


def solve(mesh, normals, traces, room, tag):
    """Regularize on the mesh and veto local worsening in either observed view."""
    n = len(mesh.points)
    weight = np.zeros((2, n))
    target = np.zeros_like(weight)
    for j, t in enumerate(traces):
        if t is None:
            continue
        target[j, t.ids] = t.residual if tag == "residual" else t.target
        weight[j, t.ids] = t.weight
    paired = (weight > 0).all(0)
    consistent = (target.prod(0) > 0) & (abs(target[0] - target[1]) <= MAX_PAIR_DIFFERENCE_MM)
    use = paired & consistent if tag == "consensus" else (~paired | consistent)
    use &= weight.sum(0) > 0
    total = weight.sum(0)
    raw = (weight * target).sum(0) / np.maximum(total, 1e-9)
    # A damped Jacobi solve on the original one-ring graph. Unobserved vertices
    # cannot move, including all vertices whose views disagree.
    limit = LIMITS[tag]
    rhs = total * np.clip(raw, -2 * limit, 2 * limit)
    graph = adjacency(mesh)
    movement = np.zeros(n)
    for _ in range(5):
        proposal = (rhs + 0.60 * (graph @ movement)) / (total + 0.65)
        movement = np.where(use, np.clip(proposal, -limit, limit), 0.0)
    movement *= room
    # Check the actual nonlinear field after displacement with fixed normals.
    # Never infer a gain just from the linearized target.
    for t in traces:
        if t is not None:
            bad = ~(t.mismatch(movement) < t.before - 1e-5)
            movement[t.ids[bad]] = 0
    # Protect especially thin triangles against a reversal at a mask boundary.
    base = mesh.area_vectors()
    for _ in range(16):
        result = TriangleMesh(mesh.points + normals * movement[:, None], mesh.triangles)
        unsafe = (result.area_vectors() * base).sum(1) <= 0.25 * (base * base).sum(1)
        if not unsafe.any():
            break
        movement[mesh.triangles[unsafe].ravel()] = 0
    else:
        raise ValueError("Failed to stabilize local faces")
    moved = movement != 0
    by_view = {}
    for name, t in zip(("source", "cross"), traces, strict=True):
        if t is None:
            continue
        after = t.mismatch(movement)
        if not np.all(after <= t.before + 1e-6):
            raise ValueError("Increased local fit error")
        by_view[name] = {
            "observations": len(t.ids),
            "moved": int(moved[t.ids].sum()),
            "mean_before_mm": float(t.before.mean()),
            "mean_after_mm": float(after.mean()),
        }
    return result, {
        "eligible": int(use.sum()),
        "moved": int(moved.sum()),
        "both": int(paired.sum()),
        "max_mm": float(abs(movement).max()),
        "views": by_view,
    }


def propose(
    base: Path, meshes: dict[str, TriangleMesh]
) -> tuple[dict[str, dict[str, TriangleMesh]], dict]:
    reg = json.loads((base / "registration.json").read_text())
    views = [
        load_view(base, reg, "source", "native.nii.gz"),
        load_view(base, reg, "cross", "other.nii.gz"),
    ]
    axes = [v.pose[:3, :3].T @ v.image.direction[:, 2] for v in views]
    if abs(axes[0] @ axes[1]) > np.cos(np.deg2rad(40.0)):
        raise ValueError("Expected separate orientation families")
    models = {k: dict(meshes) for k in LIMITS}
    info = {
        "registration_sha256": sha256_file(base / "registration.json"),
        "fitting_views": ["source", "cross"],
        "criterion": "Lower absolute refined distance on every observed fixed tangent profile. "
        "Fit observations only, evaluated before resection of the changed mesh.",
        "variants": {k: {"limit_mm": v, "parts": {}} for k, v in LIMITS.items()},
    }
    bones = [k for k in meshes if group(k) == "vertebrae"]
    if not bones:
        raise ValueError("No vertebrae")
    for key in bones:
        mesh = meshes[key]
        normals = mesh.point_normals()
        traces = [observe(v, key, mesh, normals) for v in views]
        room = clearance(meshes, key)
        for tag, model in models.items():
            model[key], stats = solve(mesh, normals, traces, room, tag)
            info["variants"][tag]["parts"][key] = stats
    for tag, model in models.items():
        facts = geometry(meshes, model)
        if not facts["passed"] or facts["max_mm"] > LIMITS[tag] + 1e-9:
            raise ValueError("Unsafe motion")
        rec = info["variants"][tag]
        rec["geometry"] = facts
        rec["moved_vertices"] = sum(p["moved"] for p in rec["parts"].values())
    return models, info


def run(base, baseline, out):
    digest = verify_sidecar(baseline)
    models, info = propose(base, read(baseline))
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    info["baseline_sha256"] = digest
    for tag, model in models.items():
        path = out / f"{tag}.npz"
        with path.open("xb") as stream:
            np.savez_compressed(
                stream,
                **{k + "__v": m.points for k, m in model.items()},
                **{k + "__f": m.triangles for k, m in model.items()},
            )
        record = info["variants"][tag]
        record["sha256"] = write_sidecar(path)
        print(tag, record["moved_vertices"], record["geometry"], flush=True)
    write(out / "fit.json", {"tags": list(models), "info": info})


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
