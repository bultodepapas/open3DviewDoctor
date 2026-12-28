"""Project frozen surfaces to accepted native images and describe within-frame signal."""

import base64
import gzip
import json
import sys
from pathlib import Path

import numpy as np
from scipy.ndimage import distance_transform_edt

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
sys.path[:0] = [str(LAB), str(LAB / "v4"), str(LAB / "v6"), str(LAB / "v7")]
from cuts import intersect
from planes7 import compare_paths, encode
from refine import registered
from stage6 import verified, verify_sidecar, write, write_sidecar
from surface import read
from viewer.pack import compressed

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import Volume
from trasluz.mesh import to_polydata
from trasluz.mesh.voxelise import revoxelise
from trasluz.simulate.section import Plane, contours

TAGS = ("v7", "v5", "legacy", "display")


def checked(folder, name, hashes):
    path = folder / name
    if path.is_symlink() or verify_sidecar(path) != hashes[name]:
        raise ValueError(f"Stale input {name}")
    return path


def save_pack(dest, items):
    dest.write_text(compressed(json.dumps(items, separators=(",", ":"), allow_nan=False).encode()))
    return write_sidecar(dest)


def central_mask(mesh, volume, thickness):
    """Sample each native pixel at the plane center and ± one third of the center spacing."""
    pitch = volume.spacing[2]
    if not 0 < pitch / 3 < thickness / 2:
        raise ValueError("Cannot safely place three planes in this slab")
    vox = volume.patient_to_index(mesh.points)
    if vox.max(0)[2] < 0 or vox.min(0)[2] > volume.shape[2] - 1:
        return None
    lo = np.maximum(0, np.floor(vox[:, :2].min(0)).astype(int) - 1)
    hi = np.minimum(volume.shape[:2], np.ceil(vox[:, :2].max(0)).astype(int) + 2)
    if np.any(hi <= lo):
        return None
    affine = volume.affine.copy()
    affine[:3, 2] /= 3
    affine[:3, 3] += affine[:3, :2] @ lo - affine[:3, 2]
    grid = Volume(np.empty((*tuple(hi - lo), 3 * volume.shape[2]), "u1"), affine)
    mask = revoxelise(mesh, grid)
    return tuple(slice(i, j) for i, j in zip(lo, hi)), mask.reshape(*mask.shape[:2], -1, 3)


def describe(mask, spacing, raw, frame):
    """A conservative display statistic for an estimated compartment, never a tissue assay."""
    center = mask[:, :, 1]
    if not center.any():
        return None
    stable = mask.all(axis=2)
    distance = distance_transform_edt(np.pad(stable, 1), sampling=spacing)[1:-1, 1:-1]
    sample = raw[distance >= 1.5]
    result = {"center": int(center.sum()), "n": int(sample.size)}
    if sample.size >= 12 and frame[-1] > frame[0]:
        levels = np.percentile(sample, [25, 50, 75])
        # Midrank accounts for equal values in the original precision, before windowing.
        pct = (np.searchsorted(frame, levels, "left") + np.searchsorted(frame, levels, "right")) * (
            50 / len(frame)
        )
        result["rank"] = np.round(pct, 1).tolist()
    return result


def frame_rows(key, img, matrix, info, meshes):
    if (
        not info["accepted"]
        or list(img.shape) != info["shape"]
        or not np.allclose(img.spacing, info["spacing"])
    ):
        raise ValueError("Acquisition mismatch")
    grid = Volume(img.data, np.linalg.solve(matrix, img.affine))
    if not np.allclose(grid.spacing, img.spacing) or not np.isfinite(img.data).all():
        raise ValueError("Invalid grid or signal")
    t = info["thickness_mm"]
    low, high = np.percentile(img.data, [0.1, 99.9])
    if high <= low:
        raise ValueError("Invalid window")
    rows = []
    frames = []
    for idx in range(img.shape[2]):
        mat = grid.affine.copy()
        mat[:3, 3] += mat[:3, 2] * idx
        raw = img.data[:, :, idx]
        frames.append(np.sort(raw, axis=None))
        view = np.uint8(np.clip((raw.astype(float) - low) / (high - low), 0, 1) * 255 + 0.5)
        rows.append(
            {
                "key": key,
                "k": idx + 1,
                "size": list(img.shape[:2]),
                "thickness": t,
                "matrix": mat.tolist(),
                "inverse": np.linalg.inv(mat).tolist(),
                "timing": [round(info["tr_ms"]), round(info["te_ms"], 1), *info["inversion_ms"]],
                "offset": round(grid.spacing[2] / 3, 3),
                "regions": {},
                "pixels": compressed(view.T.tobytes()),
            }
        )
    for name, mesh in meshes.items():
        region = central_mask(mesh, grid, t)
        if region is None:
            continue
        (x, y), mask = region
        for i, row in enumerate(rows):
            entry = describe(mask[:, :, i, :], grid.spacing[:2], img.data[x, y, i], frames[i])
            if entry:
                row["regions"][name] = entry
    return rows


def project(meshes, rows, verify=False):
    result, checks = [], []
    polys = {k: to_polydata(m) for k, m in meshes.items()}
    for row in rows:
        matrix = np.asarray(row["matrix"])
        plane = Plane(np.empty(row["size"], dtype="u1"), matrix, row["thickness"])
        # The native contour algorithm resolves vertex ties by nudging z by 1.7e-7
        # slice intervals. Use the same infinitesimal displacement in the VTK cut.
        vtk_matrix = matrix.copy()
        if verify:
            vtk_matrix[:3, 3] -= 1.7e-7 * matrix[:3, 2]
        paths = {}
        for key, m in meshes.items():
            ctrl = list(intersect(polys[key], vtk_matrix))
            if verify:
                path = contours(m, plane)
                if ctrl or path:
                    checks.append(compare_paths([plane.place(c) for c in path], ctrl))
            else:
                path = [plane.to_plane(c)[:, :2] for c in ctrl]
            paths[key] = path
        result.append(encode(paths))
    if verify and (not checks or np.max(checks) > 0.005):
        raise ValueError("Cross-section engines disagree")
    return result, checks


def run(data, out):
    old = data / "round7"
    manifest = verified(old / "manifest.json")["files"]

    def inputs(name):
        return checked(old, name, manifest)

    meshes = read(inputs("combined.npz"))
    info = verified(data / "round6/acquisition.json")
    regs = json.loads(inputs("support.json").read_text())["registration_sha256"]
    previous = json.loads(inputs("planes.json").read_text())
    base_keys = list(dict.fromkeys(row["key"] for row in previous))
    folders = [
        (data / "base", "base", base_keys + ["t1"]),
        (data / "axial-fit", "axial_fit", sorted(k for k in info if k.startswith("fit"))),
    ]
    rows = []
    for folder, label, keys in folders:
        if sha256_file(folder / "registration.json") != regs[label]:
            raise ValueError("Unverified registration")
        for key, img, matrix in registered(folder, keys):
            if key in base_keys:
                title = next(r["name"] for r in previous if r["key"] == key)
            else:
                title = "Sagittal T1" if key == "t1" else "Axial T1 group " + key[3:]
            stack = frame_rows(key, img, matrix, info[key], meshes)
            rows.extend(dict(r, name=title) for r in stack)
            print(title, len(stack), flush=True)
    if {r["key"] for r in rows} != {k for k, v in info.items() if v["accepted"]}:
        raise ValueError("Unexpected coverage")
    save_pack(out / "images.pack", rows)
    finish(data, out, rows)


def finish(data, out, rows):
    old = data / "round7"
    manifest = verified(old / "manifest.json")["files"]

    def inputs(name):
        return checked(old, name, manifest)

    previous = json.loads(inputs("planes.json").read_text())
    regs = json.loads(inputs("support.json").read_text())["registration_sha256"]
    meshes = read(inputs("combined.npz"))
    n = len(previous)
    for i, r in enumerate(previous):
        if any(r[k] != rows[i][k] for k in ("key", "size", "k", "thickness")) or not np.allclose(
            r["matrix"], rows[i]["matrix"], rtol=0, atol=1e-6
        ):
            raise ValueError("Incompatible previous image planes")
    packs = {"images": verify_sidecar(out / "images.pack")}
    for tag in TAGS:
        model = read(inputs(tag + ".npz"))
        lines = json.loads(gzip.decompress(base64.b64decode(inputs(tag + ".pack").read_text())))
        if len(lines) != n:
            raise ValueError("Unmatched previous outlines")
        extra, checks = project(model, rows[n:], tag == "v7")
        if tag == "v7":
            soft = {k: v for k, v in meshes.items() if k not in model}
            overlays, soft_checks = project(soft, rows, True)
            packs["soft"] = save_pack(out / "soft.pack", overlays)
            errors = np.array(checks + soft_checks)
        packs[tag] = save_pack(out / (tag + ".pack"), lines + extra)
        print(tag, len(extra), flush=True)
    write(
        out / "signal.json",
        {
            "frames": [{k: v for k, v in r.items() if k != "pixels"} for r in rows],
            "prior": n,
            "packs": packs,
            "verified_sections": len(errors),
            "max_length_error_mm": float(errors[:, 0].max()),
            "max_vertex_gap_mm": float(errors[:, 1].max()),
            "acquisition": verify_sidecar(data / "round6/acquisition.json"),
            "registrations": regs,
            "parent": verify_sidecar(old / "manifest.json"),
            "convention": "Within-frame midrank of internal voxel quartiles. Includes image background. Uncalibrated.",
        },
    )
    print("Added", len(rows) - n, "planes. New cross-checks", len(errors), errors.max(0))


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
