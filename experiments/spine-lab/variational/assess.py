"""Test a frozen illustration against the original planes and a separate fixed reference."""

import argparse
import os
import sys
from pathlib import Path
from statistics import fmean

from inputs import CORE, FIT, LAB, TEST, document, read_inputs, registered, sealed

sys.path.insert(0, str(LAB / "gold08"))
from benchmark import compare
from compare08 import review_planes
from reference import put, surfaces
from seal_gold import check

from trasluz.bench.judge import MIN_SLICES, read_slices


def private_output(out):
    root = LAB.parents[1] / "data" / "spine-lab"
    if (
        root.is_symlink()
        or root.parent.is_symlink()
        or out.is_symlink()
        or not out.resolve().is_relative_to(root)
    ):
        raise ValueError("Use a private lab directory")


def frozen(manifest, base, out):
    private_output(out)
    data = document(out / "frozen.json")
    _, table, provenance = read_inputs(manifest, base)
    if (
        data["inputs"] != provenance
        or not data["final_contacts"]["passed"]
        or not data["starting_contacts"]["passed"]
        or set(data["decisions"]) != set(CORE)
        or set(data["files"])
        != {"before.glb", "model.glb", "before.npz", "after.npz", "fields.npz"}
        or any(sealed(out / k) != v for k, v in data["files"].items())
    ):
        raise ValueError("Stale or unverified endpoints")
    return data, table, [surfaces(out / name) for name in ("before.npz", "after.npz")]


def paired(scores):
    """Evaluate the same slice numbers with both meshes. Empty evidence stays empty."""
    common = sorted(scores[0].keys() & scores[1].keys())
    rows = [[i, scores[0][i].net, scores[1][i].net] for i in common]
    return {
        "paired": rows,
        "excluded": sorted(scores[0].keys() ^ scores[1].keys()),
        "delta": fmean(b - a for _, a, b in rows) if len(rows) >= MIN_SLICES else None,
    }


def assess_stack(view, pose, image, models):
    result = {}
    for key in CORE:
        old, new = [model[key] for model in models]
        crossings = review_planes(old, new, image, thickness=view.thickness)
        centre = paired([read_slices(view, part, pose) for part in (old, new)])
        result[key] = {"crossings": crossings, "contour": centre}
    return result


def run(manifest, volumes, base, out, gold, baseline_audit=None):
    data, _, models = frozen(manifest, base, out)
    source = data["inputs"]["source"]
    gold_info = check(gold)
    if (
        gold_info.get("edition") != "GOLD 03"
        or gold_info["volume"] != source
        or gold_info["source"] != data["inputs"]["manifest"]
    ):
        raise ValueError("Expected a sealed GOLD 03 with matching source and V14 frame")
    print("Fixed reference verified", flush=True)
    report = {
        "frozen": sealed(out / "frozen.json"),
        "edition": gold_info["edition"],
        "reference": sealed(gold / "release.json"),
        "series": {},
    }
    acquisitions = set()
    for k in FIT + TEST:
        digest = sealed(volumes / (k + ".nii.gz"))
        if digest in acquisitions:
            raise ValueError("Duplicate image between series")
        acquisitions.add(digest)
        views, local = registered(manifest, volumes, [k])
        view, pose = views[k]
        result = assess_stack(view, pose, local[k][0], models)
        report["series"][k] = {
            "role": "fit" if k in FIT else "audit",
            "hash": digest,
            "parts": result,
        }
        print("Checked series", flush=True)
    keys = out / "keys.json"
    put(keys, list(CORE))
    for k in ("before", "model"):
        if k == "before" and baseline_audit is not None:
            previous = document(baseline_audit)
            cached = (
                previous["model"]
                if previous["model"]["candidate_sha256"] == data["files"]["before.glb"]
                else previous["before"]
            )
            if (
                previous["reference"] != report["reference"]
                or cached["reference_sha256"] != sealed(gold / "gold.glb")
                or cached["keys_sha256"] != sealed(keys)
                or cached["source_sha256"] != source
                or cached["max_sample_edge_mm"] != 1.0
                or cached["tolerance_mm"] != 1.0
                or set(cached["parts"]) != set(CORE)
            ):
                raise ValueError("Incompatible cached comparison")
            report[k] = cached
            report["baseline_audit"] = sealed(baseline_audit)
        else:
            report[k] = compare(
                gold / "gold.glb", out / f"{k}.glb", keys, gold_info["volume"], source
            )
        if report[k]["missing"] or report[k]["candidate_sha256"] != data["files"][f"{k}.glb"]:
            raise ValueError("Incomplete or stale reference comparison")
    put(out / "audit.json", report)
    print("Comparison verified", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "volumes", "base", "out", "gold"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--baseline-audit", type=Path)
    run(**vars(parser.parse_args()))
