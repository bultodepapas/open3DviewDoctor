"""Build a new display package from a completed main run and a matching V13 review."""

import argparse
import os
import subprocess
from pathlib import Path

from canonical import HERE, build, document, folder, put, surfaces
from contacts14 import make
from export14 import export
from overview14 import overview
from recheck14 import recheck
from repair14 import repair
from verify14 import verify, voxel_changes
from web14 import prepare, publish


def assemble(run, review, output, volumes):
    raw = folder(output.name + "-baseline")
    if output.exists() or raw.exists():
        raise FileExistsError("Use a fresh tag for the package and its baseline")
    build(run, review, raw)
    passed = make(raw)
    first = document(raw / "contacts.json")
    if not passed:
        if any(not state["passed"] for state in first["states"][1:]):
            raise ValueError("Incompatible experimental geometry")
        if not all(f.endswith(" self-crossings") for f in first["states"][0]["failures"]):
            raise ValueError("Unresolved boundary or topology conflict")
        repair(raw, output)
        if not make(output):
            raise ValueError("Repaired display failed its contact check")
        original = raw
    else:
        raw.rename(output)
        original = None
    # Preparation binds the pre-repair display used by both the overlays and voxel audit.
    prepare(output, original)
    audit = voxel_changes(
        output, surfaces(output / "assembly.npz"), document(output / "lineage.json")
    )
    if any(x["centres_changed"] for x in audit.values()):
        raise ValueError("Display repair changed voxel centre membership")
    for mode in ("build", "render", "old", "fit", "close", "side"):
        subprocess.run(
            ["bash", str(HERE / "lab.sh"), output.name, mode], cwd=HERE.parents[2], check=True
        )
    export(output)
    if original is not None:
        recheck(output, volumes)
    publish(output)
    overview(output)
    put(output / "manifest.json", verify(output))
    print("Verified package", output / "index.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("review_tag", type=folder)
    parser.add_argument("new_tag", type=folder)
    parser.add_argument("volumes", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    assemble(args.run, args.review_tag, args.new_tag, args.volumes)
