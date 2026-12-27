"""Partial muscle and vessel layers in LPS. Preserve gaps and clip unresolved conflicts."""

import json
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage as nd

from trasluz.core.hashing import verify_sidecar, write_sidecar
from trasluz.core.volume import Volume, load_nifti
from trasluz.mesh.surface import mesh_stats
from trasluz.mesh.voxelise import revoxelise

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from round3_fit import dump
from surface import iso, read, save


def largest(mask):
    labels, n = nd.label(mask)
    if not n:
        return mask
    return labels == 1 + np.argmax(np.bincount(labels.ravel())[1:])


def vessel(mask, source):
    idx = np.array(np.where(mask))
    lo = idx.min(1) - np.array([7, 7, 2])
    hi = idx.max(1) + np.array([7, 7, 2])
    pitch = 0.7
    scale = pitch / np.asarray(source.spacing)
    shape = np.ceil((hi - lo) / scale).astype(int) + 1
    affine = source.affine.copy()
    affine[:3, 3] = source.index_to_patient(lo)
    affine[:3, :3] *= scale
    sampled = nd.affine_transform(
        mask.astype("f"),
        np.diag(scale),
        offset=lo,
        output_shape=shape,
        order=1,
        mode="grid-constant",
    )
    field = nd.gaussian_filter(sampled, 1.05) - 0.59
    field[(field > 0) & ~largest(field > 0)] = -0.01
    return iso(field, Volume(sampled, affine), np.zeros(3), passes=1)


def reserve(mesh, before, pitch=0.58):
    low = mesh.points.min(0) - 2.5
    high = mesh.points.max(0) + 2.5
    aff = np.diag([pitch] * 3 + [1.0])
    aff[:3, 3] = low
    grid = Volume(np.zeros(np.ceil((high - low) / pitch).astype(int) + 1, "u1"), aff)
    mask = revoxelise(mesh, grid)
    occupied = np.zeros_like(mask)
    for neighbor in before.values():
        if not ((neighbor.points.max(0) < low).any() or (neighbor.points.min(0) > high).any()):
            occupied |= revoxelise(neighbor, grid)
    if not occupied.any():
        return mesh, 1.0
    gap = nd.distance_transform_edt(~occupied) * pitch
    if not (mask & (gap < 1.15)).any():
        return mesh, 1.0
    # The hard safety clearance applies only to the optional layer. No bone moves.
    remain = largest(mask & (gap > 1.23))
    kept = float(remain.sum() / mask.sum())
    if kept < 0.80:
        return None, kept
    field = nd.gaussian_filter(remain.astype("f"), 0.85) - 0.52
    field[(field > 0) & ~largest(field > 0)] = -0.01
    return iso(field, grid, np.zeros(3), passes=1), kept


def layers(base, out):
    for k in ["context.npz", "muscle_parts.npz", "final.npz", "muscle_parts.json"]:
        verify_sidecar(out / k)
    if json.loads((out / "muscle_parts.json").read_text())["sha256"] != verify_sidecar(
        out / "muscle_parts.npz"
    ):
        raise ValueError("Unscored muscle masks")
    source = load_nifti(base / "source.nii.gz")
    parts = read(out / "final.npz")
    candidates = read(out / "muscle_parts.npz")
    with np.load(out / "context.npz") as z:
        for key in ("aorta", "inferior_vena_cava"):
            if key in z and z[key].sum() > 500:
                candidates[key] = vessel(z[key], source)
    details = {}
    for k, m in candidates.items():
        new, keep = reserve(m, parts)
        if new is None:
            details[k] = {"reason": "excessive clipping", "fraction": keep}
            continue
        stats = mesh_stats(new)
        if not stats.watertight or stats.signed_volume_mm3 <= 0:
            raise ValueError("Open shell")
        details[k] = {
            "reason": "retained",
            "fraction": keep,
            "partial": True,
            "faces": len(new.triangles),
        }
        parts[k] = new
        print(k, round(keep, 4), flush=True)
    save(out / "combined.npz", parts, source)
    dump(out / "layers.json", details)
    write_sidecar(out / "layers.json")


if __name__ == "__main__":
    layers(*map(Path, sys.argv[1:]))
