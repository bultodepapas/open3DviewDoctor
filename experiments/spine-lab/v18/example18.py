"""Rebuild the post-hoc example where the two local checks took different paths."""

import argparse
import json
from pathlib import Path

from compare18 import DEMO, challenge, geometry, proposals, studio_job
from preview18 import preview

from trasluz.core.hashing import sha256_bytes, sha256_file


def example(source, folder):
    seed = 1819
    scenario = "local_warp"
    arms = (*DEMO, "m")
    manifest = json.loads((source / "manifest.json").read_text())
    if seed not in manifest["seeds"] or "m" not in manifest["arms"]:
        raise ValueError("Expected the follow-up cohort")
    rows = [
        row
        for row in json.loads((source / "results.json").read_text())
        if row["seed"] == seed and row["scenario"] == scenario and row["arm"] in arms
    ]
    case, _ = challenge(seed, scenario)
    candidates = proposals(case, followup=True)
    folder.mkdir(parents=True, exist_ok=False)
    for arm in arms:
        (row,) = (r for r in rows if r["arm"] == arm)
        labels, decision = candidates[arm]
        if (
            row["failed"]
            or row["sha256"] != sha256_bytes(labels.tobytes())
            or row["decision"] != decision
        ):
            raise ValueError("Could not reproduce the scored candidate")
        meshes, record = geometry(labels, case.truth)
        if record["failed"]:
            raise ValueError(record["failed"])
        studio_job(folder / arm, meshes, case.image, arm, manifest["recipe_ids"].get(arm))
    manifest["demo"] = {"seed": seed, "scenario": scenario, "arms": arms, "post_hoc": True}
    manifest["sources"]["v18/example18.py"] = sha256_file(Path(__file__))
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (folder / "results.json").write_text(json.dumps(rows, indent=2) + "\n")
    preview(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    example(args.source, args.folder)
