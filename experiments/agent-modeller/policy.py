"""The skill's working order as a fixed program, through the agent's tools only.

python policy.py <work folder> [--name NAME] [--strict]

It stands in for an agent that follows skills/blender-modeller word for word, so that the result can
be repeated. It sees what the tools return and nothing else: no truth, no file of the run. With
``--strict`` it keeps only what counts as measured; without it, it also keeps what the checks accept
as modelled.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

from trasluz.tools import Registry, Workspace

#: What the skill says to try, gentlest first.
WAYS = {
    "default": {},
    "reach 0.75": {"reach": 0.75},
    "reach 1": {"reach": 1.0},
    "follow 1": {"follow": 1.0},
    "reach 1 follow 1": {"reach": 1.0, "follow": 1.0},
}
TESTED = 3


def kind(name: str) -> str:
    """Structures that behave alike, told by the first word of the name the tools give."""
    return name.split()[0]


def work(task):
    root, study, name, strict = task
    workspace = Workspace(root)
    agent = Registry(workspace, session=workspace.session(f"{name}-{study}"), caller="policy")

    def call(tool, **arguments):
        answer = agent.call(tool, arguments)
        if not answer["ok"]:
            return None
        return answer["result"]

    report = call("list_studies")["studies"][study]["latest"]["report_id"]
    opened = call("model_open", report_id=report, start_new=True)
    space, kinds = opened["workspace_id"], defaultdict(list)
    for s in opened["structures"]:
        kinds[kind(s["name"]["en"])].append(s)

    def rebuild(ids, way, **more):
        steps = [{"name": "rebuild", "parameters": WAYS[way]}]
        if "hold_out" not in more:
            steps.append({"name": "restore_volume"})
        return call("model_apply", workspace_id=space, structure_ids=ids, operations=steps, **more)

    chosen = {}
    for name_, members in kinds.items():
        sample = [s["structure_id"] for s in sorted(members, key=lambda s: -s["slices"])[:TESTED]]
        gain = {}
        for way in WAYS:
            out = rebuild(sample, way, hold_out=True)
            held = [h for h in (out or {}).get("held_out", []) if h.get("pipeline_error_mm")]
            if held and 2 * sum(h["better"] for h in held) > len(held):
                gain[way] = sum(h["error_mm"] / h["pipeline_error_mm"] for h in held) / len(held)
        order = sorted(gain, key=gain.get)
        chosen[name_] = order[:1]
        if not order:
            continue
        # The best way first; where it is not kept, one gentler way; otherwise the measured surface.
        left, tries = [s["structure_id"] for s in members], [order[0]]
        if "default" in gain and order[0] != "default":
            tries.append("default")
        for way in tries:
            again = []
            for at in range(0, len(left), 24):
                out = rebuild(left[at : at + 24], way, keep_modelled=not strict) or {}
                again += [r["structure_id"] for r in out.get("results", []) if r["kept"]["code"] != "kept"]
            left = again
            if not left:
                break
    done = call("model_submit", workspace_id=space)
    folder = agent.session.resolve("mw", space)
    return {"study": study, "chosen": chosen, "counts": done["counts"], "workspace": folder}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("--name", default="policy")
    p.add_argument("--strict", action="store_true")
    a = p.parse_args()
    runs = list(json.loads((a.work / "runs.json").read_text()))
    tasks = [(a.work / "space", n, a.name, a.strict) for n in range(len(runs))]
    with Pool(6) as pool:
        done = pool.map(work, tasks, chunksize=1)
    out = {runs[d["study"]]: d for d in done}
    (a.work / f"{a.name}.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    for name, d in out.items():
        print(name, d["chosen"], d["counts"], flush=True)


if __name__ == "__main__":
    main()
