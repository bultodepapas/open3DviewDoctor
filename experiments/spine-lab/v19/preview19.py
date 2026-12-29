"""Build the offline V19 comparison from verified synthetic GLBs."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v17"))

from compare17 import TABLE
from protocol17 import HIDDEN, PLANES
from stress19 import challenge

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import sha256_bytes, verify_sidecar
from trasluz.core.volume import Volume
from trasluz.export.glb import read_glb
from trasluz.mesh import TriangleMesh
from trasluz.mesh.voxelise import revoxelise


def checked_panel(folder, row, truth, region):
    arm = row["arm"]
    path = folder / arm / "model.glb"
    verify_sidecar(path)
    nodes, extras = read_glb(path)
    if row["failed"] or extras.get("synthetic") is not True or extras["arm"] != arm:
        raise ValueError(f"Expected a checked synthetic V19 model for {arm}")
    if set(nodes) != {s.key for s in TABLE.structures}:
        raise ValueError(f"Unexpected GLB parts for {arm}")
    labels = np.zeros_like(truth)
    for s in TABLE.structures:
        node = nodes[s.key]
        mesh = TriangleMesh(gltf_m_to_lps_mm(node.points), node.triangles)
        mask = revoxelise(mesh, Volume(labels, np.eye(4)))
        if labels[mask].any():
            raise ValueError("Exported objects overlap on the grid")
        labels[mask] = s.label
    wrong = labels != truth
    counts = {
        "local": int(wrong[region & HIDDEN].sum()),
        "hidden": int(wrong[HIDDEN].sum()),
        "native": int(wrong[PLANES].sum()),
        "all": int(wrong.sum()),
    }
    if counts != row["mesh"] or sha256_bytes(labels.tobytes()) != row["sha256"]:
        raise ValueError(f"The GLB does not reproduce the evaluated labels for {arm}")
    changes = [[int(i), int(labels.flat[i])] for i in np.flatnonzero(wrong)]
    return {"changes": changes, **counts}


ARMS = ("ij", "m", "n", "o")
SCENARIOS = ("patch", "real", "weak_false", "weak_real")


def focus(case, region):
    """Centre the illustration on an observed column of the injected mask error."""
    x, y, _ = np.nonzero(region)
    band = np.zeros_like(region)
    band[x.min() : x.max() + 1, y.min() : y.max() + 1] = True
    if not np.array_equal(band, region):
        raise ValueError("Expected a rectangular scoring region spanning all Z planes")
    changed = (case.truth[:, PLANES] != case.cross) & region[:, PLANES]
    columns = np.argwhere(changed.any(axis=2))
    if not len(columns):
        raise ValueError("No shifted label inside the scoring region")
    i, j = columns[np.argmin(np.square(columns - columns.mean(axis=0)).sum(axis=1))]
    k = np.flatnonzero(changed[i, j]).mean()
    return {
        "band": [int(x.min()), int(x.max()), int(y.min()), int(y.max())],
        "x": int(i),
        "y": int(np.arange(region.shape[1])[PLANES][j]),
        "z": int(k),
    }


def preview(folder: Path):
    meta = json.loads((folder / "manifest.json").read_text())["demo"]
    if not meta or tuple(meta["scenarios"]) != SCENARIOS or tuple(meta["arms"]) != ARMS:
        raise ValueError("Unknown demonstration")
    seed = int(meta["seed"])
    rows = json.loads((folder / "results.json").read_text())
    patch, _, region = challenge(seed, "patch")
    data = {"seed": seed, "shape": patch.truth.shape, **focus(patch, region)}
    column = (data["y"] - PLANES.start) // PLANES.step
    examples = []
    for scenario in SCENARIOS:
        case, intensity, area = challenge(seed, scenario)
        if not np.array_equal(area, region) or not np.array_equal(case.cross, patch.cross):
            raise ValueError("Expected paired complementary masks and scoring regions")
        demo = [r for r in rows if r["seed"] == seed and r["scenario"] == scenario]
        panels = []
        for arm in ARMS:
            (row,) = (r for r in demo if r["arm"] == arm)
            panels.append(checked_panel(folder / scenario, row, case.truth, area))
            if arm == "o":
                panels[-1]["unresolved"] = int(row.get("decision", {}).get("unresolved", 0))
        examples.append(
            {
                "truth": "".join(map(str, case.truth.ravel().tolist())),
                "signal": intensity[:, column].tolist(),
                "arms": panels,
            }
        )
    data["examples"] = examples
    data["mask"] = patch.cross[:, column].tolist()
    template = Path(__file__).with_name("sections19.html").read_text(encoding="utf-8")
    with (folder / "comparacion.html").open("x", encoding="utf-8") as out:
        out.write(template.replace("/*DATA*/", json.dumps(data, allow_nan=False)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    preview(parser.parse_args().folder)
