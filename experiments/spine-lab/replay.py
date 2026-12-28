"""Replay a set of modelling decisions in a fresh local folder, without any network provider."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from jsonschema import validate
from operator_api import TASK

from trasluz.core.hashing import write_sidecar

HERE = Path(__file__).resolve().parent


def replay(base, plans, out, axial=None):
    root = HERE.parents[1]
    parent = (root / "data/spine-lab").resolve()
    if not out.resolve().is_relative_to(parent) or out.exists():
        raise ValueError("Choose a new, private run folder in data/spine-lab")
    os.umask(0o077)
    os.environ.pop("DEEPSEEK_API_KEY", None)
    os.environ["MPLCONFIGDIR"] = str(parent / "plots")
    first = out / "pass1"
    first.mkdir(parents=True)
    for stage, (schema, _) in TASK.items():
        doc = json.loads((plans / (stage + ".json")).read_text())
        if doc["stage"] != stage:
            raise ValueError("Unexpected stage")
        validate(doc["arguments"], schema)
        (first / (stage + ".json")).write_text(json.dumps(doc, indent=2, allow_nan=False))

    def run(script, *args):
        subprocess.run([sys.executable, HERE / (script + ".py"), *args], cwd=root, check=True)

    def blender(folder, *args):
        subprocess.run(["bash", HERE / "blender_local.sh", folder, *args], cwd=root, check=True)

    run("surface", base, first)
    run("score", base, first)
    blender(first, "sculpt")
    run("deliver", "check", base, first)
    run("score", base, first, "final", "reference")
    folder = first
    if axial:
        run("axial", axial, first)
        run("score", base, first, "axial")
        folder = out / "pass2"
        run("promote", first, folder)
    blender(folder, "inspect")
    run("deliver", "publish", base, folder)
    names = [
        k
        for k in json.loads((base / "registration.json").read_text())["series"]
        if k.startswith("ax") or k == "stir"
    ]
    if names:
        run("paired", base, folder, *names)
    camera = json.loads((folder / "finish.json").read_text())["arguments"]["view"]
    blender(folder, "render", "1550", "20", "final-" + camera)
    blender(folder, "reopen")
    write_sidecar(folder / "columna.blend")
    print("Saved and reopened", folder, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument("plans", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--axial", type=Path)
    args = p.parse_args()
    replay(
        args.base.resolve(),
        args.plans.resolve(),
        args.output.resolve(),
        args.axial.resolve() if args.axial else None,
    )
