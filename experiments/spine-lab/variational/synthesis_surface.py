"""Bind the unchanged, reviewed surface. Estimates cannot authorize a mesh edit."""

from pathlib import Path

import assess
import compare_consensus
from inputs import CORE, FIT, LAB, TEST, document, sealed

from trasluz.core.hashing import sha256_file

HERE = Path(__file__).resolve().parent
SCENE = {
    "model.glb",
    "plan.json",
    "card0.npy",
    "card1.npy",
    "card2.npy",
    "review.html",
    "frozen.json",
}
SURFACE = {"after.npz", "before.npz", "before.glb", "model.glb", "fields.npz"}
OUTPUTS = SCENE | SURFACE | {"scene-inputs.json", "scene.blend", "informe.html", "audit.json"}


def verify(manifest, volumes, base, parent, surface, gold):
    old = document(parent / "frozen.json")
    frozen, _, _ = assess.frozen(manifest, base, surface)
    checked = document(surface / "checked.json")
    meta = document(surface / "scene-inputs.json")
    audit = document(surface / "audit.json")
    original = assess.check(gold)
    source = frozen["inputs"]["source"]
    if (
        frozen["method"] != "consensus"
        or frozen["rule"] != compare_consensus.verify(HERE / "consensus-results")
        or frozen["choice"] != sha256_file(HERE / "fusion-results/validation.json")
        or frozen["validation"] != sha256_file(HERE / "consensus-results/comparison.json")
        or frozen["parent"] != sealed(parent / "checked.json")
        or frozen["files"]["before.glb"] != old["files"]["model.glb"]
        or frozen["files"]["before.npz"] != old["files"]["after.npz"]
        or any(Path(k).name != k or sha256_file(HERE / k) != v for k, v in frozen["code"].items())
        or any(
            frozen["code"].get(k) != v
            for k, v in compare_consensus.sources().items()
            if Path(k).name == k
        )
    ):
        raise ValueError("Unverified surface lineage")
    if (
        not checked["checks"]["passed"]
        or not checked["blender_reopened"]
        or checked["source"] != source
        or set(frozen["files"]) != SURFACE
        or set(checked["inputs"]) != OUTPUTS
        or set(meta["files"]) != SCENE
        or any(checked["inputs"][k] != sealed(surface / k) for k in OUTPUTS)
        or any(checked["inputs"][k] != v for k, v in meta["files"].items())
        or meta["exporter"] != sha256_file(LAB.parents[1] / "studio/scene_export.py")
    ):
        raise ValueError("Stale surface package")
    sources = {k: sealed(volumes / (k + ".nii.gz")) for k in FIT + TEST}
    if (
        meta["sources"] != sources
        or {k: v["hash"] for k, v in audit["series"].items()} != sources
        or frozen["acquisitions"] != {k: sources[k] for k in FIT}
        or audit["frozen"] != checked["inputs"]["frozen.json"]
        or audit["reference"] != sealed(gold / "release.json")
        or audit["edition"] != "GOLD 03"
        or original["edition"] != audit["edition"]
        or original["volume"] != source
        or original["source"] != frozen["inputs"]["manifest"]
    ):
        raise ValueError("Unmatched reference or images")
    for m in ("before", "model"):
        result = audit[m]
        if (
            result["candidate_sha256"] != checked["inputs"][m + ".glb"]
            or result["reference_sha256"] != sealed(gold / "gold.glb")
            or result["keys_sha256"] != sealed(surface / "keys.json")
            or result["source_sha256"] != source
            or result["missing"]
            or set(result["parts"]) != set(CORE)
        ):
            raise ValueError("Unverified reference comparison")
    return {
        "checked": sealed(surface / "checked.json"),
        "files": checked["inputs"],
        "gold": audit["reference"],
        "edition": audit["edition"],
        "modified": False,
    }
