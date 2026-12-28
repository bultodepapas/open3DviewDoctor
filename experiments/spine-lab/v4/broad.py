"""Alternate, cropped sagittal muscle groups. Never bridge from the separate MuscleMap stacks."""

import json
import sys
from pathlib import Path

import numpy as np
from layers import dump, load_nifti, mesh_stats, read, reserve, save, verify_sidecar, vessel
from round3_fit import clone

from trasluz.core.hashing import write_sidecar
from trasluz.core.volume import Volume
from trasluz.mesh.voxelise import revoxelise


def in_field(grid, source, core, group, thickness):
    """Compare only voxel centres lying within the sagittal slabs."""
    ijk = np.column_stack(np.where(core))
    xyz = source.patient_to_index(grid.index_to_patient(ijk))
    inside = np.all((xyz >= -0.5) & (xyz < np.array(source.shape) - 0.5), axis=1)
    inside &= np.abs(xyz[:, 2] - np.rint(xyz[:, 2])) * source.spacing[2] <= thickness / 2
    return {
        "core_in_slabs": int(inside.sum()),
        "common_in_slabs": int(group[tuple(ijk[inside].T)].sum()),
    }


def broad(base, out):
    dest = out / "broad"
    dest.mkdir(exist_ok=False)
    for n in ("previous.npz", "desk.blend"):
        clone(out / n, dest / n)
    for n in ["combined.npz", "context.npz"]:
        verify_sidecar(out / n)
    source = load_nifti(base / "source.nii.gz")
    stacks = read(out / "combined.npz")
    parts = {k: v for k, v in stacks.items() if not k.startswith("ax")}
    report = {}
    reg = json.loads((base / "registration.json").read_text())
    with np.load(out / "context.npz", allow_pickle=False) as z:
        for k in z:
            if not k.startswith(("iliopsoas_", "autochthon_")):
                continue
            m = vessel(z[k], source)
            new, fraction = reserve(m, parts, pitch=0.78)
            if new is None:
                report[k] = {"skipped": True, "fraction": fraction}
                continue
            stats = mesh_stats(new)
            if not stats.watertight or stats.signed_volume_mm3 <= 0:
                raise ValueError("Not closed")
            parts[k] = new
            member = "1" if k.endswith("_left") else "2"
            codes = ["512"] if k.startswith("ilio") else ["510", "511"]
            test = {}
            thickness = json.loads((out / "acquisition.json").read_text())["source"]["thickness_mm"]
            for name, step in reg["series"].items():
                if not name.startswith("ax") or not step["accepted"]:
                    continue
                vol = load_nifti(base / (name + ".nii.gz"))
                grid = Volume(vol.data, np.linalg.inv(np.array(step["matrix"])) @ vol.affine)
                a = revoxelise(new, grid)
                b = np.zeros_like(a)
                for label in codes:
                    tag = name + "_" + label + member
                    if tag in stacks:
                        b |= revoxelise(stacks[tag], grid)
                test[name] = dict(
                    **in_field(grid, source, b, a, thickness),
                    common=int((a & b).sum()),
                    axial_core=int(b.sum()),
                    axial_inside=float((a & b).sum() / max(b.sum(), 1)),
                )
            report[k] = {
                "retained": fraction,
                "partial": True,
                "agrees": test,
                "triangles": len(new.triangles),
            }
    save(dest / "combined.npz", parts, source)
    dump(dest / "layers.json", report)
    write_sidecar(dest / "layers.json")
    print(list(report))


if __name__ == "__main__":
    broad(*map(Path, sys.argv[1:]))
