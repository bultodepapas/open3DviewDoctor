"""How far the agent's surfaces are from the thin labels, against the pipeline's own.

python evaluate.py <work folder> <name.json written by policy.py or play.py> <out.jsonl>

Every step of a workspace is rebuilt from its record and scored, also the ones that were not kept,
so that it can be seen whether the checks turned away the worse ones. No agent ever sees this.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from studies import group
from sweep import build, piece_of
from truth import Truth

from trasluz.mesh import TriangleMesh
from trasluz.modeler import sandbox
from trasluz.modeler.records import read_mesh
from trasluz.modeler.rundir import RunFolder
from trasluz.modeler.workspace import Modelling


def attempts(folder: Path):
    """(number, structure id, verdict, chain of operations or None for a script) of every step."""
    for step in sorted((folder / "steps").glob("*")):
        verdict = json.loads((step / "verdict.json").read_text())
        history = json.loads((step / "history.json").read_text())
        script = any(h["script"] == "script" for h in history)
        chain = None if script else [(h["script"], h["parameters"]) for h in history]
        yield int(step.name), verdict, chain, step


def replay(folder: Path, run: RunFolder, step: Path, structure: str, part: str) -> TriangleMesh | None:
    """A script's result, by running it again in the sandbox."""
    m = Modelling(folder, run)
    m.state.parts = {}
    try:
        box, path, _, _ = m._run([structure], {"kind": "script", "cases": ["full"]},
                                 (step / "script.py").read_text())  # fmt: skip
    except (ValueError, sandbox.NoSandbox):
        return None
    with box:
        return read_mesh(path / "out" / f"{structure}.{part}.npz")


def job(task):
    work, study, run_key, space = task
    run = RunFolder(work / "space/private/runs" / run_key / "out")
    folder = work / "space/private/runs" / run_key / "modelling" / space
    m, truth = Modelling(folder, run), Truth(work, study)
    back = {k: i for i, k in m.state.ids.items()}
    numbers = [s for s in m.state.steps if s.kind != "undo"]
    kept = {n: s.kept for n, s in zip([s.number for s in numbers], numbers, strict=True)}
    rows = []
    base = {}
    for key in run.shown():
        label = run.structure(key).label
        base[key] = truth.error(run.measured(key), label)
        rows.append({"study": study, "key": key, "class": group(key), "step": 0, "what": "pipeline",
                     "decision": "measured", "kept": True, **base[key]})  # fmt: skip
        part = m.state.parts.get(back[key], {}).get("main")
        final = run.measured(key) if part is None else read_mesh(folder / part.file, part.sha256)
        error = truth.error(final, label) if part else base[key]
        rows.append({"study": study, "key": key, "class": group(key), "step": -1, "what": "final",
                     "decision": part.verdict.decision if part else "measured",
                     "changed": part is not None, "kept": True, **error})  # fmt: skip
    for number, verdict, chain, step in attempts(folder):
        if verdict["part"] != "main":
            continue
        key = verdict["key"]
        e, measured = run.evidence(key), run.measured(key)
        if chain is None:
            mesh = replay(folder, run, step, back[key], "main")
        else:
            mesh = build(piece_of(e, measured), chain)
        if mesh is None or not len(mesh.triangles):
            continue
        rows.append({
            "study": study, "key": key, "class": group(key), "step": number,
            "what": "script" if chain is None else " + ".join(
                " ".join([n, *(f"{k}={v}" for k, v in p.items() if k in ("reach", "follow"))])
                for n, p in chain
            ),
            "decision": verdict["decision"], "reasons": verdict["reasons"], "kept": kept.get(number),
            **truth.error(mesh, run.structure(key).label),
        })  # fmt: skip
    return rows


def compared(rows, before, after, value):
    """Mean per class of patients' means, as in experiments/thick-slice."""
    out = {}
    for c in [*sorted({r["class"] for r in rows}), "all"]:
        mine = [r for r in before if c in ("all", r["class"])]
        theirs = [r for r in after if c in ("all", r["class"])]
        by = lambda rs: np.mean([
            np.mean([r[value] for r in rs if r["study"] == s]) for s in sorted({r["study"] for r in rs})
        ])  # fmt: skip
        out[c] = (len(mine), by(mine), by(theirs)) if mine and theirs else None
    return out


def report(rows) -> None:
    pipeline = [r for r in rows if r["what"] == "pipeline"]
    final = [r for r in rows if r["what"] == "final"]
    at = {(r["study"], r["key"]): r for r in pipeline}
    # Measured only: where the final part is not measured, the pipeline's surface stays.
    strict = [r if r["decision"] == "measured" else at[r["study"], r["key"]] for r in final]
    steps = [r for r in rows if r["step"] > 0]
    first = {}
    for r in steps:
        first.setdefault((r["study"], r["key"]), r)
    raw = [first.get(k, at[k]) for k in at]
    for value in ("mean", "p95"):
        print(f"\n{value} surface error, mm (mean over patients)")
        print(f"{'class':12s}{'n':>4s}{'pipeline':>10s}{'as made':>10s}{'as kept':>10s}{'measured only':>15s}")
        columns = [compared(rows, pipeline, x, value) for x in (raw, final, strict)]
        for c, first_ in columns[0].items():
            if first_:
                rest = "".join(f"{col[c][2]:{w}.3f}" for col, w in zip(columns, (10, 10, 15), strict=True))
                print(f"{c:12s}{first_[0]:4d}{first_[1]:10.3f}{rest}")
    print("\nsteps by decision, and how their error compares with the pipeline's surface")
    groups = defaultdict(list)
    for r in steps:
        groups[r["decision"]].append(r["mean"] / at[r["study"], r["key"]]["mean"] - 1)
    for d, v in groups.items():
        v = np.array(v)
        print(f"{d:10s} {len(v):4d} steps, mean change {100 * v.mean():+.1f} %, closer in {(v < 0).sum()}, further in {(v > 0).sum()}")
    reasons = defaultdict(int)
    for r in steps:
        for x in r["reasons"] if r["decision"] != "measured" else []:
            reasons[r["decision"], x] += 1
    print("reasons:", {f"{d}: {x}": n for (d, x), n in sorted(reasons.items())})
    for name, chosen in (("as kept", final), ("measured only", strict)):
        change = [r["mean"] / at[r["study"], r["key"]]["mean"] - 1 for r in chosen]
        touched = [c for c in change if c != 0]
        print(f"{name}: {len(touched)} of {len(change)} structures changed, "
              f"{sum(c < -0.05 for c in touched)} closer by more than 5 %, {sum(c > 0.05 for c in touched)} further")  # fmt: skip


def main() -> None:
    work, name, out = Path(sys.argv[1]).resolve(), sys.argv[2], Path(sys.argv[3])
    done = json.loads((work / f"{name}.json").read_text())
    tasks = [(work, study, *d["workspace"].split("/")) for study, d in done.items()]
    with Pool(6) as pool:
        rows = [r for part in pool.map(job, tasks, chunksize=1) for r in part]
    out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    report(rows)


if __name__ == "__main__":
    main()
