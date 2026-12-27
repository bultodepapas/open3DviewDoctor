"""How far a surface is from the thin truth of a simulated case. Never shown to an agent.

The folders are those of experiments/thick-slice/series.py: ``<case>/{sag,cor,ax}`` with
``image.nii.gz`` and ``labels.nii.gz`` (the model's labels on that series), ``truth.nii.gz``.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from trasluz.bench import Case, View
from trasluz.core.volume import Volume, load_nifti
from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface, surface_samples
from trasluz.verify.roundtrip import mask_surface

#: Labels of TotalSegmentator's total_mr that the truth of SPIDER also has, and the truth's values.
NAMES = {19: "vertebrae", 20: "intervertebral_discs"}
TRUTH = {"vertebrae": (1, 99), "intervertebral_discs": (201, 299)}
#: The model and the people who drew the truth do not outline the same processes. Only places where
#: both mean the same part count: within this of the model's own surface, in mm.
SAME_PART = 3.0


def load_case(folder: str | Path, order=("sag", "cor", "ax")) -> Case:
    folder, views = Path(folder), []
    for n, name in enumerate(order, start=1):
        if not (folder / name / "image.nii.gz").exists():
            continue
        image = load_nifti(folder / name / "image.nii.gz")
        image = image.with_data(image.data.astype(np.float32))
        views.append(View(f"v{n}", image, load_nifti(folder / name / "labels.nii.gz"), "T2"))
    return Case(tuple(views), dict(NAMES))


def truth_surfaces(folder: str | Path, home: Volume, series: str = "sag") -> dict[str, TriangleMesh]:
    folder = Path(folder)
    thin = load_nifti(folder / "truth.nii.gz")
    motion = np.eye(4)
    if (folder / "motion.json").exists():
        motion = np.array(json.loads((folder / "motion.json").read_text()).get(series, np.eye(4)))
    thin = Volume(thin.data, np.linalg.inv(motion) @ thin.affine)
    # The truth only where the thick series has data: its ends are not the series' fault.
    grid = np.stack(np.meshgrid(*map(np.arange, thin.shape), indexing="ij"), -1).reshape(-1, 3)
    q = home.patient_to_index(thin.index_to_patient(grid))
    inside = np.all((q >= -0.5) & (q <= np.array(home.shape) - 0.5), axis=1).reshape(thin.shape)
    return {
        key: mask_surface(thin.with_data(inside & (thin.data >= lo) & (thin.data <= hi)))
        for key, (lo, hi) in TRUTH.items()
    }


def _pick(mesh: TriangleMesh, n: int) -> np.ndarray:
    points, area = surface_samples(mesh, 2.0)
    return points[np.random.default_rng(0).choice(len(points), n, p=area / area.sum())]


def error(mesh: TriangleMesh, truth: TriangleMesh, first: TriangleMesh, n: int = 20000) -> dict[str, float]:
    """Mean and 95th percentile of the distance, both ways, where ``first`` (the model's own
    surface) and the truth mean the same part."""
    a, b = _pick(mesh, n), _pick(truth, n)
    d = distance_to_surface(a, truth)
    e = distance_to_surface(b, mesh)[distance_to_surface(b, first) <= SAME_PART]
    d = d[(distance_to_surface(a, first) <= SAME_PART) & (d <= 2 * SAME_PART)]
    return {"mean_mm": float((d.mean() + e.mean()) / 2), "p95_mm": float(max(np.percentile(d, 95), np.percentile(e, 95)))}
