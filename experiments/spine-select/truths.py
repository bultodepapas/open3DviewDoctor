"""How far a surface is from the thin mask. Exact distances from points to triangles, both ways.

What is compared is what thick-slice/surfaces.py ``compare_same_part`` compares: the model and the people who
drew the masks do not outline the same processes, so only surface within 3 mm of the reference counts.
The points on the truth, and which of them count, are the same for every candidate of a structure.
"""

from __future__ import annotations

from pathlib import Path

import _paths  # noqa: F401
import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkDoubleArray
from vtkmodules.vtkFiltersCore import vtkImplicitPolyDataDistance

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh, to_polydata
from trasluz.mesh.distance import distance_to_surface, surface_samples
from trasluz.mesh.threads import use_vtk_threads
from trasluz.verify.roundtrip import mask_surface

SAME_PART = 3.0  #: as thick-slice/outlines.py
POINTS, PARTS = 16000, 4
MIN_VOXELS = 500
COVERED_MM = 1.0


def signed_distance(points: np.ndarray, mesh: TriangleMesh) -> np.ndarray:
    """As ``distance_to_surface``, negative inside."""
    use_vtk_threads()
    tool = vtkImplicitPolyDataDistance()
    tool.SetInput(to_polydata(mesh))
    out = vtkDoubleArray()
    tool.FunctionValue(numpy_to_vtk(np.ascontiguousarray(points), deep=True), out)
    return vtk_to_numpy(out).copy()


def matched(root: Path, case: str, image: Volume, drawn: Volume, wanted: dict[str, int]) -> tuple[Volume, dict]:
    """The thin mask within the thick series, and for each structure the label of the same kind there that the
    model's overlaps most."""
    from outlines import truth_of  # needs scikit-image, which only the lab has
    from surfaces import inside_box

    truth = inside_box(truth_of(root, case, "sag"), image)
    at = np.argwhere(truth.data > 0)
    q = np.rint(image.patient_to_index(truth.index_to_patient(at))).astype(int)
    ok = np.all((q >= 0) & (q < image.shape), axis=1)
    mine, theirs = drawn.data[tuple(q[ok].T)], truth.data[tuple(at[ok].T)]
    out = {}
    for key, v in wanted.items():
        kind = theirs == 100 if "canal" in key else theirs > 200 if "disc" in key else theirs < 100
        count = np.bincount(theirs[(mine == v) & kind])
        if len(count) and count.max() >= MIN_VOXELS:
            out[key] = int(count.argmax())
    return truth, out


def goals(root: Path, case: str, image: Volume, drawn: Volume, wanted: dict[str, int]) -> dict[str, TriangleMesh]:
    """The truth's surface for each structure."""
    truth, label = matched(root, case, image, drawn, wanted)
    return {key: mask_surface(truth.with_data(truth.data == v)) for key, v in label.items()}


def pick(mesh: TriangleMesh, seed: int, n: int = POINTS) -> np.ndarray:
    points, area = surface_samples(mesh, 2.0)
    return points[np.random.default_rng(seed).choice(len(points), n, p=area / area.sum())]


class Against:
    """One structure: its truth, and the reference that says which part counts."""

    def __init__(self, truth: TriangleMesh, reference: TriangleMesh, seed: int = 0):
        self.truth, self.reference, self.seed = truth, reference, seed
        self.spots = pick(truth, seed)
        self.same = distance_to_surface(self.spots, reference) <= SAME_PART
        self.share = float(self.same.mean())

    def of(self, mesh: TriangleMesh) -> dict:
        points = pick(mesh, self.seed + 1)
        signed = signed_distance(points, self.truth)
        d = np.abs(signed)
        same = (distance_to_surface(points, self.reference) <= SAME_PART) & (d <= 2 * SAME_PART)
        e = distance_to_surface(self.spots, mesh)
        # Four separate sets of points: their spread is the noise of the mean.
        part = np.arange(POINTS) % PARTS
        means = [
            float((d[same & (part == i)].mean() + e[self.same & (part == i)].mean()) / 2) for i in range(PARTS)
        ]
        d, e_all, e = d[same], e, e[self.same]
        far = points[same][d.argmax()] if d.max() >= e.max() else self.spots[self.same][e.argmax()]
        return {
            "mean": float((d.mean() + e.mean()) / 2),
            "parts": means,
            "p95": float(max(np.percentile(d, 95), np.percentile(e, 95))),
            "max": float(max(d.max(), e.max())),
            "at": [round(float(x), 2) for x in far],
            "outward": float(signed[same].mean()),
            "covered": float((e_all <= COVERED_MM).mean()),
            "whole": float((np.abs(signed).mean() + e_all.mean()) / 2),
        }


def overlaps(key: str, mesh: TriangleMesh, others: dict[str, TriangleMesh]) -> dict:
    """How much of a surface lies inside a neighbour's: corners deeper than 0.05 mm, the deepest, neighbours."""
    count, deepest, met = 0, 0.0, 0
    p = mesh.points
    for name, other in others.items():
        if name == key:
            continue
        near = ((p > other.points.min(0)) & (p < other.points.max(0))).all(1)
        if not near.any():
            continue
        inside = -signed_distance(p[near], other)
        n = int((inside > 0.05).sum())
        count, met, deepest = count + n, met + (n > 0), max(deepest, float(inside.max()))
    return {"corners": count, "share": count / len(p), "deepest_mm": deepest, "neighbours": met}
