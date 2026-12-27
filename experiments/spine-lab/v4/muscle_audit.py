"""Back-project partial muscle meshes into each source contrast for internal consistency."""

import json
import sys
from pathlib import Path

import numpy as np
from forward import project

from trasluz.core.hashing import sha256_file, verify_sidecar
from trasluz.core.volume import load_nifti

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from round3_fit import dump, input_view
from surface import read


def evaluate(base, axial, out):
    verify_sidecar(out / "combined.npz")
    verify_sidecar(out / "acquisition.json")
    source = json.loads((out / "acquisition.json").read_text())
    records = json.loads((out / "muscle_parts.json").read_text())
    meshes = read(out / "combined.npz")
    results = {}
    for folder, prefix, contrast in [(base, "ax", "t2"), (axial, "fit", "t1")]:
        reg = json.loads((folder / "registration.json").read_text())
        for key, entry in records["groups"].items():
            if not entry["accepted"]:
                continue
            series = prefix + key[2:]
            vol, matrix = input_view(folder, reg, series)
            path = out / "muscles" / series / "mask.nii.gz"
            if sha256_file(path) != entry["hash_" + contrast]:
                raise ValueError("Prediction changed")
            labels = load_nifti(path)
            for name, mesh in meshes.items():
                if not name.startswith(key + "_"):
                    continue
                reference = labels.data == int(name.split("_")[1])
                pred = project(mesh, vol, matrix, source[series]["thickness_mm"], sigma_mm=0.35)
                hit = (pred * reference).sum(dtype=float)
                size = pred.sum(dtype=float)
                results.setdefault(name, {})[contrast] = {
                    "retained": float(hit / reference.sum()),
                    "inside": float(hit / size),
                    "soft_dice": float(2 * hit / (reference.sum() + size)),
                }
    dump(out / "muscle_projection.json", results)
    for c in ["t1", "t2"]:
        for k in ["inside", "retained", "soft_dice"]:
            x = [values[c][k] for values in results.values()]
            print(c, k, len(x), np.mean(x), min(x), max(x))


if __name__ == "__main__":
    evaluate(*map(Path, sys.argv[1:]))
