"""Build separate partial muscle candidates from the shared support of two axial predictions."""

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage as nd

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import Volume, load_nifti
from trasluz.mesh.surface import TriangleMesh, mesh_stats

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from surface import iso

NAMES = {
    value + suffix: name + "_" + side
    for value, name in [
        (5100, "thoracolumbar_multifidus"),
        (5110, "erector_spinae"),
        (5120, "psoas_major"),
        (5130, "quadratus_lumborum"),
    ]
    for suffix, side in [(1, "left"), (2, "right")]
}
MIN_DICE = 0.65
MIN_COVERAGE = 0.60
MIN_PLANES = 3
MIN_VOLUME = 1000.0
MIN_COMPONENT = 0.80
INSET = 0.5
PITCH = 0.72
LEVEL = 0.613


def rigid(matrix):
    matrix = np.asarray(matrix, float)
    if (
        matrix.shape != (4, 4)
        or not np.isfinite(matrix).all()
        or not np.allclose(matrix[3], [0, 0, 0, 1])
        or not np.allclose(matrix[:3, :3].T @ matrix[:3, :3], np.eye(3), atol=1e-6)
        or np.linalg.det(matrix[:3, :3]) < 0
    ):
        raise ValueError("Expected a proper rigid registration")
    return matrix


def native(root, reg, out, name):
    raw = root / f"{name}.nii.gz"
    path = out / "muscles" / name / "mask.nii.gz"
    if sha256_file(raw) != reg["inputs"][raw.name]:
        raise ValueError("Image changed after registration")
    reference = load_nifti(raw)
    mask = load_nifti(path)
    if not reference.same_grid(mask):
        raise ValueError("Mask grid differs from acquisition")
    if np.argmax(reference.spacing) != 2 or not np.allclose(
        reference.direction.T @ reference.direction, np.eye(3), atol=1e-4
    ):
        raise ValueError("Expected orthogonal voxels with slice axis last")
    if (
        not np.isfinite(mask.data).all()
        or mask.data.min() < 0
        or mask.data.max() > 65535
        or not np.equal(mask.data, np.rint(mask.data)).all()
    ):
        raise ValueError("Expected non-negative integral labels")
    # Keep the original affine. A registration maps base LPS to image LPS.
    matrix = rigid(reg["series"][name]["matrix"])
    return Volume(
        mask.data.astype(np.int32), np.linalg.inv(matrix) @ reference.affine
    ), sha256_file(path)


def project(target, source):
    """Nearest centres within each voxel's half-open footprint. -1 means outside."""
    transform = np.linalg.solve(source.affine, target.affine)
    return nd.affine_transform(
        source.data.astype(np.int32, copy=False),
        transform,
        output_shape=target.shape,
        order=0,
        mode="grid-constant",
        cval=-1,
        prefilter=False,
    )


def largest(mask):
    groups, n = nd.label(mask)
    if not n:
        return np.zeros_like(mask)
    sizes = np.bincount(groups.ravel())
    return groups == 1 + np.argmax(sizes[1:])


def core_mesh(grid, mask):
    """Inset in the acquired planes. Linearly interpolate only between consecutive planes."""
    lower, upper = np.array([(x.min(), x.max()) for x in np.nonzero(mask)]).T
    patch = mask[tuple(slice(a, b + 1) for a, b in zip(lower, upper, strict=True))]
    spacing = np.array(grid.spacing)
    pad = np.maximum(2, np.ceil(2.5 / spacing[:2]).astype(int))
    patch = np.pad(patch, ((pad[0], pad[0]), (pad[1], pad[1]), (0, 0)))
    for k in range(patch.shape[2]):
        distance = nd.distance_transform_edt(patch[:, :, k], sampling=spacing[:2])
        patch[:, :, k] &= distance > INSET + min(spacing[:2]) / 2
    blurred = nd.gaussian_filter(patch.astype("f"), sigma=0.65 / spacing[:2], axes=(0, 1))
    # Keep native plane centres at integer indices, including oblique acquisitions.
    steps = max(1, int(np.ceil(spacing[2] / PITCH)))
    shape = np.maximum(3, np.rint((np.array(patch.shape) - 1) * spacing / PITCH).astype(int) + 1)
    shape[2] = (patch.shape[2] - 1) * steps + 1
    scale = (np.array(patch.shape) - 1) / (shape - 1)
    sampled = nd.zoom(blurred, shape / np.array(patch.shape), order=1, prefilter=False)
    # Close both ends against a single exterior sample, never beyond half a slice.
    field = np.pad(sampled, ((0, 0), (0, 0), (1, 1)))
    field = nd.gaussian_filter(field, sigma=0.32 / (spacing * scale), mode="constant")
    positive = field > LEVEL
    if not positive.any():
        return None
    field[positive & ~largest(positive)] = 0
    if any(field.take([0, -1], axis=i).max() >= LEVEL for i in range(3)):
        return None
    affine = grid.affine.copy()
    affine[:3, :3] *= scale
    affine[:3, 3] = grid.index_to_patient(lower - np.r_[pad, scale[2]])
    dense = Volume(field, affine)
    mesh = iso(field - LEVEL, dense, np.zeros(3), passes=0)
    # Validate the same precision used in the archive.
    return TriangleMesh(mesh.points.astype("f"), mesh.triangles)


def compare(t2, t1):
    t1_on_t2 = project(t2, t1)
    common = t1_on_t2 >= 0
    seen = project(t1, t2) >= 0
    records, meshes = {}, {}
    for label, name in NAMES.items():
        a = t2.data == label
        b = t1.data == label
        both = a & (t1_on_t2 == label)
        n_a = int((a & common).sum())
        n_b = int((t1_on_t2 == label).sum())
        n = int(both.sum())
        total = n_a + n_b
        planes = np.flatnonzero(both.any(axis=(0, 1)))
        row = {
            "name": name,
            "label": label,
            "partial": True,
            "accepted": False,
            "dice": 2 * n / total if total else None,
            "coverage_t2": n_a / max(1, int(a.sum())),
            "coverage_t1": int((b & seen).sum()) / max(1, int(b.sum())),
            "intersection_mm3": n * t2.voxel_volume_mm3,
            "planes": len(planes),
            "slice_indices": planes.tolist(),
            "t2_common_voxels": n_a,
            "t1_on_t2_voxels": n_b,
            "intersection_voxels": n,
        }
        records[label] = row
        if not a.any() or not b.any():
            row["reason"] = "absent_label"
        elif min(row["coverage_t2"], row["coverage_t1"]) < MIN_COVERAGE:
            row["reason"] = "limited_coverage"
        elif row["dice"] is None or row["dice"] < MIN_DICE:
            row["reason"] = "low_dice"
        elif len(planes) < MIN_PLANES:
            row["reason"] = "few_planes"
        elif row["intersection_mm3"] < MIN_VOLUME:
            row["reason"] = "small_volume"
        else:
            main = largest(both)
            row["component_fraction"] = int(main.sum()) / n
            row["component_planes"] = np.flatnonzero(main.any(axis=(0, 1))).tolist()
            if (
                row["component_fraction"] < MIN_COMPONENT
                or len(row["component_planes"]) < MIN_PLANES
                or main.sum() * t2.voxel_volume_mm3 < MIN_VOLUME
            ):
                row["reason"] = "fragmented"
                continue
            mesh = core_mesh(t2, main)
            if mesh is None:
                row["reason"] = "empty_core"
                continue
            stats = mesh_stats(mesh)
            row.update(
                mesh_mm3=float(stats.signed_volume_mm3),
                triangles=stats.n_triangles,
                closed=stats.watertight,
            )
            if (
                not stats.watertight
                or stats.signed_volume_mm3 <= 0
                or np.any(np.linalg.norm(mesh.area_vectors(), axis=1) <= 1e-12)
            ):
                row["reason"] = "invalid_geometry"
                continue
            row.update(accepted=True, reason="candidate")
            meshes[label] = mesh
    return records, meshes


def run(base, axial, out):
    reg1, reg2 = [json.loads((p / "registration.json").read_text()) for p in (base, axial)]
    for filename in ("source.nii.gz", "native.nii.gz"):
        if not (
            reg1["inputs"][filename]
            == reg2["inputs"][filename]
            == sha256_file(base / filename)
            == sha256_file(axial / filename)
        ):
            raise ValueError("Different base registrations")
    items = {}
    report = {
        "parts": {},
        "groups": {},
        "thresholds": {
            "min_dice": MIN_DICE,
            "min_coverage": MIN_COVERAGE,
            "min_planes": MIN_PLANES,
            "min_volume_mm3": MIN_VOLUME,
            "min_component_fraction": MIN_COMPONENT,
            "inset_mm": INSET,
            "level": LEVEL,
            "pitch_mm": PITCH,
        },
        "frame": "base LPS mm",
        "scope": "Partial model consensus. The end caps and spans are inferred.",
    }
    for name, entry in reg1["series"].items():
        if not re.fullmatch("ax[0-9]+", name):
            continue
        other = "fit" + name[2:]
        group = {"t2": name, "t1": other, "accepted": False}
        report["groups"][name] = group
        if not entry["accepted"] or not reg2["series"].get(other, {}).get("accepted"):
            group["reason"] = "registration_not_accepted"
            continue
        if any(not (out / "muscles" / k / "mask.nii.gz").is_file() for k in (name, other)):
            group["reason"] = "missing_prediction"
            continue
        a, hash_a = native(base, reg1, out, name)
        b, hash_b = native(axial, reg2, out, other)
        rows, meshes = compare(a, b)
        group.update(
            accepted=True,
            reason="evaluated",
            candidates=len(meshes),
            hash_t2=hash_a,
            hash_t1=hash_b,
        )
        for label, row in rows.items():
            key = f"{name}_{label}"
            report["parts"][key] = row
            if label in meshes:
                items[key + "__v"] = meshes[label].points.astype("<f4")
                items[key + "__f"] = meshes[label].triangles.astype("<i4")
        print(name, len(meshes), "candidates", flush=True)
    path = out / "muscle_parts.npz"
    np.savez_compressed(path, **items)
    report["sha256"] = write_sidecar(path)
    record = out / "muscle_parts.json"
    record.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    write_sidecar(record)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for field in ("base", "axial", "out"):
        p.add_argument(field, type=Path)
    args = p.parse_args()
    run(args.base, args.axial, args.out)
