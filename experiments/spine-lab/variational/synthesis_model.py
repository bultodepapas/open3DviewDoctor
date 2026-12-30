"""Synthesis 20. A fixed differential correction to the version 19 adaptive signal."""

import json
import sys
from pathlib import Path

import numpy as np
import synthesis
import synthesis_fit as fit
import synthesis_select as selection
import ten_blend
import ten_core
import ten_trial
import weave

from trasluz.core.hashing import sha256_file

FOLDER = selection.HERE / "synthesis-results"


def definition(folder):
    path = folder / "development.json"
    development = json.loads(path.read_bytes())
    scores = selection.select(development["errors"])
    weights = np.array(development["weights"])
    if (
        development["code"] != selection.signatures()
        or scores != development["selection"]
        or development["fit"] != list(fit.FIT)
        or development["development"] != list(fit.DEV)
        or development["metrics"] != list(ten_trial.METRICS)
        or development["cases"] != list(ten_blend.CASES)
        or weights.shape != (3, 65)
        or not np.isfinite(weights).all()
    ):
        raise ValueError("Stale development run")
    ridge, strength, step = scores["parameters"]
    return {
        "id": "variational-synthesis-20",
        "kind": "spine-lab experimental reconstruction",
        "development": sha256_file(path),
        "implementation": {
            **selection.signatures(),
            "synthesis_model.py": sha256_file(Path(__file__)),
        },
        "input": "Registered Slabs, normalized primary and eligible same-polarity intersecting views",
        "passes": [
            "Exclude withheld planes before scaling",
            "Fusion 16 with screened rays",
            "Gaussian mixture and tensor diffusion",
            "Adaptive 19 plus cubic contrast proposal",
            "Two-scale local differential regression",
            "Box and acquisition consistency projection",
        ],
        "factor": ten_core.FACTOR,
        "trial": scores["chosen"],
        "ridge": [1.0e-6, 1.0e-7, 1.0e-8][ridge],
        "strength": strength,
        "projected_step": step,
        "weights": weights[ridge].tolist(),
        "limits": {"absolute": 0.08, "local_sd_fraction": 0.32, "retained_rms_per_sigma": 0.4},
        "geometry": {"source": "consensus-18", "update": False, "reference": "GOLD 03"},
        "review": [
            "Compare original neighbors and orthogonal profiles on the same grid.",
            "Inspect differences against adaptive 19 and the withheld-slice errors.",
            "Keep unobserved transitions uncertain. Never convert an estimate into new surface permission.",
        ],
        "agent": {"prompts": [], "tools": []},
        "clinical_validation": False,
    }


def load(folder=FOLDER):
    spec = json.loads((folder / "recipe.json").read_bytes())
    if spec != definition(folder):
        raise ValueError("Unverified synthesis recipe")
    return spec


def estimate(p, c, spec):
    x = c["adaptive"]
    delta = synthesis.correction(p, c, spec["weights"])
    return synthesis.refine(
        p, x, delta, synthesis.limit(p, x), spec["strength"], spec["projected_step"]
    )


def reconstruct(reference, others, *, hidden=(), folder=FOLDER):
    """Return the same public X,Y,Z result type as Fusion 16. Scale on retained data only."""
    spec = load(folder)
    p = ten_core.prepare(reference, others, hidden=hidden)
    x = estimate(p, ten_blend.candidates(p), spec)
    return weave.Result(
        *(np.moveaxis(v, 0, -1) for v in (p.initial, x, p.coverage)),
        p.affine,
        np.moveaxis(p.project(x), 0, -1),
    )


if __name__ == "__main__":
    output = Path(sys.argv[1])
    recipe = definition(output)
    with (output / "recipe.json").open("x") as stream:
        json.dump(recipe, stream, indent=2, allow_nan=False)
        stream.write("\n")
    load(output)
