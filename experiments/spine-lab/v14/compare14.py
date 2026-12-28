"""Retrospective paired image checks. No surface selection or changes to registrations."""

from dataclasses import asdict

import numpy as np

from trasluz.bench.case import Case, View
from trasluz.bench.judge import compare, read_slices
from trasluz.bench.stress import stress
from trasluz.fuse.register import Registration
from trasluz.mesh import TriangleMesh


def paired_review(
    view: View,
    registration: Registration,
    proposed: TriangleMesh,
    reference: TriangleMesh,
) -> dict:
    """Compare on common native sections. Positive differences favour the proposal.

    Use a supplied, fixed registration. The judge reads image intensities only.
    For a nominal difference beyond the bench margin and slice uncertainty, check
    whether its sign survives all pose and slice-depth perturbations. No inference
    is made from a small, unpaired or underpowered difference.
    """
    if not registration.accepted:
        return {"result": "excluded_registration"}
    affine = np.asarray(registration.matrix)
    delta = registration.disagreement_mm
    if (
        affine.shape != (4, 4)
        or not np.isfinite(affine).all()
        or not np.allclose(affine[3], [0, 0, 0, 1])
        or not np.allclose(affine[:3, :3].T @ affine[:3, :3], np.eye(3), atol=1e-6)
        or np.linalg.det(affine[:3, :3]) < 0
        or not np.isfinite(delta)
        or delta < 0
        or not np.isfinite(view.thickness)
        or view.thickness <= 0
    ):
        raise ValueError("Expected a rigid registration and known sampling geometry")
    a, b = (read_slices(view, m, affine) for m in (proposed, reference))
    scores = {
        "proposal": {n: asdict(s) for n, s in a.items()},
        "reference": {n: asdict(s) for n, s in b.items()},
    }
    pair = compare(a, b)
    if pair is None:
        return {**scores, "result": "no_paired_slices"}
    report = {**scores, "paired": asdict(pair), "nominal": pair.says, "result": pair.says}
    if pair.says not in ("better", "worse"):
        return report
    # Case.moved returns identity for the home view. Use a separate slot for the
    # supplied transform even for single-view comparisons, and never re-register.
    home = View(view.id + "_frame", view.image, view.labels)
    case = Case((home, view), {}, _moved={view.id: registration})
    trial = stress(case, view.id, proposed, reference)
    if trial is None:
        report["result"] = "insufficient_stress"
    else:
        report["stress"] = {**asdict(trial), "undone_by": trial.undone_by}
        report["result"] = "mixed" if trial.flips else "stable_sign_" + pair.says
    return report
