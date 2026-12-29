"""Compare proposed displacements on analytic shapes, including a gradient-only control."""

import csv
import sys
from pathlib import Path

import numpy as np
from elastic import Slab, preserve_faces, refine, trim
from inputs import LAB, initial
from shell_phantom import CONDITIONS, analytic_distance, make_case

sys.path.insert(0, str(LAB))
from surface import anchor

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh


def shape(labels, affine):
    item = Structure(
        label=1,
        key="block",
        clinical_name="Synthetic",
        name_en="Block",
        name_es="Bloque",
        model="Analytic",
    )
    raw, _ = initial(Volume(labels, affine), StructureTable(structures=[item]))
    return raw["block"]


def acquisitions(pairs):
    for data, affine in pairs:
        volume = Volume(data, affine)
        axis = int(np.argmax(volume.spacing))
        order = [i for i in range(3) if i != axis] + [axis]
        image = Volume(data.transpose(order), affine[:, order + [3]])
        yield Slab.prepare(image, image.spacing[2])


def run(seed, condition):
    labels, affine, pairs, _ = make_case(seed, condition)
    mesh = shape(labels, affine)
    views = list(acquisitions(pairs))
    locked = np.zeros(len(mesh.points), bool)
    motion, allowed, _ = refine(mesh, views, locked)
    gradient = anchor(mesh, [(v.image, np.eye(4)) for v in views], 1.0)
    ids = mesh.triangles
    area = np.linalg.norm(mesh.area_vectors(), axis=1)
    polished = trim(mesh, motion, allowed)
    # Match the existing controller's maximum step to separate budget from edge fitting.
    matched = polished / np.maximum(1, np.linalg.norm(polished, axis=1, keepdims=True) / 0.42)
    variants = {
        "initial": mesh,
        "gradient": gradient,
        "shell": TriangleMesh(mesh.points + preserve_faces(mesh, motion), ids),
        "trimmed": TriangleMesh(mesh.points + preserve_faces(mesh, polished), ids),
        "matched": TriangleMesh(mesh.points + preserve_faces(mesh, matched), ids),
    }
    row = {"seed": seed, "condition": condition, "supported": float(allowed.mean())}
    for name, result in variants.items():
        # Same faces, weights and barycentric locations across every estimate.
        centres = result.points[ids].mean(1)
        residual = np.abs(analytic_distance(seed, centres))
        row[name] = float(np.average(residual, weights=area))
        row[name + "_flips"] = int(
            np.count_nonzero(np.einsum("ij,ij->i", mesh.area_vectors(), result.area_vectors()) <= 0)
        )
    return row


if __name__ == "__main__":
    with Path(sys.argv[1]).open("x") as f:
        writer = None
        for seed in range(301, 309):
            for condition in CONDITIONS:
                row = run(seed, condition)
                if writer is None:
                    writer = csv.DictWriter(f, fieldnames=row.keys(), lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
                f.flush()
