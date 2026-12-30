"""A shareable offline demo. All inputs are generated here, without a study."""

import argparse
from pathlib import Path

import nerve_local as local
import nerve_path
import nerve_phantom
import nerve_view
import numpy as np
import support_shapes
from contacts14 import audit
from inputs import exported_precision

from trasluz.bench.case import View
from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import DisplayParameters, build_meshes


class AlternatingPlanes(local.routes.Review):
    """Two interleaved sets of distinct synthetic planes, no simulated modality claim."""

    def __init__(self, sample, height):
        self.views, self.first, self.ids, self.norm = {}, {}, {}, {}
        yz = np.arange(-24, 25) * 0.5
        for start, k in ((-9, "t1"), (-8, "source")):
            x = start + np.arange(9) * 2
            y, z, x = np.meshgrid(yz, yz, x, indexing="ij")
            pixels = sample(np.stack([x, y, z], axis=-1))
            matrix = np.array(
                [[0, 0, 2, start], [0.5, 0, 0, -12], [0, 0.5, 0, height - 12], [0, 0, 0, 1]]
            )
            vol = Volume(pixels, matrix)
            self.views[k] = (View(k, vol, vol.with_data(np.zeros_like(pixels, "u1"))), np.eye(4))
            self.first[k] = matrix
            self.norm[k] = 0.82
            for i in range(1, 10):
                self.ids[k, i] = len(self.ids) + 1


def tissues():
    groups = ("muscle", "organ", "tendon", "connective_sheet")
    centres = ((-12, 7), (-12, -7), (10, 6), (12, -6))
    result = {}
    ids = np.flatnonzero(np.isin(np.arange(31) % 5, [0, 3]))
    for group, (y, z) in zip(groups, centres, strict=True):
        mask = support_shapes.phantom(24101, group, "aligned")
        proposal = support_shapes.interpolate(mask[ids], positions=ids)
        if set(proposal.decisions) != {"filled"}:
            raise ValueError("Incomplete demo shape")
        affine = np.diag([0.95, 0.55, 0.55, 1])
        affine[:3, 3] = [-15 * 0.95, y - 31.5 * 0.55, z - 31.5 * 0.55]
        volume = Volume(proposal.mask.astype("u1"), affine)
        key = "sheet" if group == "connective_sheet" else group
        table = StructureTable(
            structures=[
                Structure(
                    key=key, label=1, name_en=key, name_es=key, clinical_name=key, model="phantom"
                )
            ]
        )
        meshes = build_meshes(volume, table, DisplayParameters(iterations=40))
        result[key] = exported_precision(meshes.meshes[key].display)
    return result


def demo():
    meshes = tissues()
    paths = {}
    for key, seed, height in (("signal", 54, 10), ("merged", 51, 0), ("blurred_pair", 52, -10)):
        prior, truth, sample, clear = nerve_phantom.scene(seed, key)
        proposal, info = nerve_path.refine(prior, sample, clear)
        mesh, line = local.tube(proposal + [0, 0, height])
        review = AlternatingPlanes(sample, height)
        hits = [h for k in ("t1", "source") for h in review.audit(k, line)]
        pairs = nerve_path.matches(hits)
        record = {
            "displayed": True,
            "reason": "prior",
            "pairs": pairs,
            "before": {"pairs": pairs, "hits": hits},
        }
        paths[key] = {
            "pairs": nerve_view.samples(review, line, record, span=12),
            "status": info["reason"],
            "truth": (truth + [0, 0, height]).tolist(),
        }
        meshes[key] = mesh
    if not audit(meshes, set())["passed"]:
        raise ValueError("Synthetic scene failed assembly checks")
    parts = {k: nerve_view.geometry(m, "guide" if k in paths else k) for k, m in meshes.items()}
    return {"synthetic": True, "parts": parts, "paths": paths}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    path = parser.parse_args().destination
    path.parent.mkdir(parents=True, exist_ok=True)
    html = nerve_view.render(demo())
    with path.open("x") as output:
        output.write(html)
