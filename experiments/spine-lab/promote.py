"""Keep the initial experiment and the further axial fit in different output folders."""

import json
import shutil
import sys
from pathlib import Path

import numpy as np
from surface import read

from trasluz.core.hashing import sha256_file, verify_sidecar, write_sidecar
from trasluz.mesh.surface import mesh_stats


def promote(first, second):
    for key in ("reference", "final", "axial"):
        verify_sidecar(first / (key + ".npz"))
    original, adjusted = (read(first / (k + ".npz")) for k in ("final", "axial"))
    record = json.loads((first / "axial.metrics.json").read_text())
    if record["digest"] != sha256_file(first / "axial.npz") or record["conflict_voxels"]:
        raise ValueError("Missing or inconsistent scores")
    if original.keys() != adjusted.keys():
        raise ValueError("Different sets of parts")
    log = {}
    for key, mesh in adjusted.items():
        before = original[key]
        if not np.array_equal(mesh.triangles, before.triangles):
            raise ValueError("Connectivity changed")
        peak = np.linalg.norm(mesh.points - before.points, axis=1).max()
        stats = mesh_stats(mesh)
        if peak > 0.3501 or not stats.watertight or stats.signed_volume_mm3 <= 0:
            raise ValueError("Geometry failed")
        log[key] = float(peak)
    second.mkdir(mode=0o700, exist_ok=False)
    for file in ("reference.npz", "reference.npz.sha256", "reference.metrics.json", "finish.json"):
        shutil.copyfile(first / file, second / file)
    shutil.copyfile(first / "axial.npz", second / "final.npz")
    write_sidecar(second / "final.npz")
    shutil.copyfile(first / "axial.metrics.json", second / "final.metrics.json")
    (second / "axial-shift.json").write_text(json.dumps(log, indent=2))


if __name__ == "__main__":
    promote(*map(Path, sys.argv[1:]))
