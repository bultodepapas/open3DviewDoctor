"""Generate a standalone Spanish comparison from the checked synthetic GLBs only."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare17 import ARMS, SEEDS, TABLE, errors
from protocol17 import phantom

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import sha256_bytes, verify_sidecar
from trasluz.core.volume import Volume
from trasluz.export.glb import read_glb
from trasluz.mesh import TriangleMesh
from trasluz.mesh.voxelise import revoxelise


def preview(folder: Path):
    truth = phantom(SEEDS[0], damaged=True).truth
    data = {"truth": "".join(map(str, truth.ravel().tolist())), "arms": []}
    rows = json.loads((folder / "results.json").read_text())
    for arm in ARMS:
        row = next(
            r
            for r in rows
            if r["seed"] == SEEDS[0] and r["scenario"] == "damage" and r["arm"] == arm
        )
        path = folder / arm / "model.glb"
        verify_sidecar(path)
        nodes, extras = read_glb(path)
        if not extras.get("synthetic") or extras["arm"] != arm or row["failed"]:
            raise ValueError("Expected a checked synthetic V17 comparison")
        labels = np.zeros_like(truth)
        for s in TABLE.structures:
            node = nodes[s.key]
            mesh = TriangleMesh(gltf_m_to_lps_mm(node.points), node.triangles)
            mask = revoxelise(mesh, Volume(labels, np.eye(4)))
            if labels[mask].any():
                raise ValueError("Exported objects overlap on the grid")
            labels[mask] = s.label
        if errors(labels, truth) != row["mesh"] or sha256_bytes(labels.tobytes()) != row["sha256"]:
            raise ValueError("The GLB does not reproduce the evaluated labels")
        changed = np.flatnonzero(labels != truth)
        data["arms"].append([[int(i), int(labels.flat[i])] for i in changed])
    template = Path(__file__).with_name("sections.html").read_text()
    with (folder / "comparacion.html").open("x") as out:
        out.write(template.replace("/*DATA*/", json.dumps(data)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    preview(parser.parse_args().folder)
