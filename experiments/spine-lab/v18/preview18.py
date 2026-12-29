"""Build the offline V18 comparison from verified synthetic GLBs."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v17"))

from compare17 import TABLE
from compare18 import DEMO, FOLLOWUP
from protocol17 import HIDDEN, PLANES
from stress18 import SEEDS, challenge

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
        raise ValueError(f"Expected a checked synthetic V18 model for {arm}")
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


def preview(folder: Path):
    meta = json.loads((folder / "manifest.json").read_text())["demo"]
    if not meta or meta["scenario"] != "local_warp":
        raise ValueError("No eligible demonstration")
    seed = meta["seed"]
    arms = (*DEMO, "m") if seed in FOLLOWUP else DEMO
    if seed not in (*SEEDS, *FOLLOWUP) or tuple(meta["arms"]) != arms:
        raise ValueError("Unknown comparison")
    case, region = challenge(seed, "local_warp")
    rows = json.loads((folder / "results.json").read_text())
    demo = [r for r in rows if r["seed"] == seed and r["scenario"] == "local_warp"]
    panels = []
    for arm in arms:
        (row,) = (r for r in demo if r["arm"] == arm)
        panels.append(checked_panel(folder, row, case.truth, region))

    # The marked band must cover exactly the region used for the local score.
    x, y, _ = np.nonzero(region)
    band = np.zeros_like(region)
    band[x.min() : x.max() + 1, y.min() : y.max() + 1] = True
    if not np.array_equal(band, region):
        raise ValueError("Expected a rectangular local warp spanning all Z planes")
    data = {
        "seed": seed,
        "shape": case.truth.shape,
        "truth": "".join(map(str, case.truth.ravel().tolist())),
        "band": [int(x.min()), int(x.max()), int(y.min()), int(y.max())],
        "arms": panels,
    }
    template = Path(__file__).with_name("sections18.html").read_text(encoding="utf-8")
    with (folder / "comparacion.html").open("x", encoding="utf-8") as out:
        out.write(template.replace("/*DATA*/", json.dumps(data)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    preview(parser.parse_args().folder)
