"""One finished run, a fixed modelling program, and what the images say before and after it.

python end_to_end.py <run folder> <out folder> [--only KEY ...] [--truth thin.nii.gz --labels KEY=N ...]

No language model takes part, so the result can be repeated. The program is what
skills/blender-modeller and skills/model-eyes tell an agent to do:

1. A structure with a reference shape: test ``fit_reference`` on hidden slices, use it only if it
   predicts them at least as well as the pipeline, and then keep what the checks accept.
2. On a CT, ``sharpen`` after that. It is kept only if the outline comes closer to the image's edges.
3. A structure that the scan cuts off: ``complete`` as a part of its own, never as measured.
4. Everything is judged again by ``merge``, which writes the model.

Then the same looks and numbers as the agents get: slices of every series, the simulated slice, the
surface, its classes, and the shadow. ``--truth`` compares with labels that no step was shown.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "experiments" / "thick-slice")]
from common import covered, slice_normal, slices_last, surface_error
from compare import displayed

from trasluz.core.volume import load_nifti
from trasluz.mesh.voxelise import revoxelise
from trasluz.modeler import references
from trasluz.modeler.eyes import Eyes, NotShown
from trasluz.modeler.merge import merge
from trasluz.modeler.records import MAIN, read_mesh
from trasluz.modeler.rundir import RunFolder
from trasluz.modeler.workspace import Modelling, StepRefused

EDGE = "edge_mean_mm"


def step(name, **parameters):
    return {"name": name, "parameters": parameters}


def mean(rows, name):
    found = [r[name] for r in rows if r.get(name) is not None]
    return round(float(np.mean(found)), 3) if found else None


def on_slices(eyes, mesh, key, series=None):
    """The numbers of every slice of one series that the structure is on."""
    v = eyes.one(series)
    low, high = eyes._on({"x": (mesh, key, "surface")}, v)
    return eyes._numbers({"x": (mesh, key, "ghost")}, v, range(low, high + 1))


def model(m, i, key, is_ct, eyes):
    """The program for one structure. Returns what happened."""
    said = {"key": key}
    if references.source_of(key) is None:
        return said | {"skipped": "no reference shape"}
    way = [step("fit_reference")]
    try:
        ours, theirs = m.hold_out(i, way)
        said |= {"held_out_mm": ours and round(ours.error_mm, 3),
                 "held_out_pipeline_mm": theirs and round(theirs.error_mm, 3)}  # fmt: skip
        if ours and theirs and ours.error_mm <= theirs.error_mm:
            verdict, kept = m.apply(i, way, keep_modelled=True)
            said["fit"] = {"decision": verdict.decision, "reasons": verdict.reasons, "kept": kept}
    except StepRefused as error:
        said["fit"] = {"refused": error.code, "detail": error.detail}
    if is_ct:
        now = m.state.parts.get(i, {}).get(MAIN)
        mesh = read_mesh(m.folder / now.file, now.sha256) if now else m.run.measured(key)
        before = mean(on_slices(eyes, mesh, key), EDGE)
        try:
            verdict, kept = m.apply(i, [step("sharpen")], keep_modelled=True)
            said["sharpen"] = {"decision": verdict.decision, "reasons": verdict.reasons}
            if kept and (now := m.state.parts.get(i, {}).get(MAIN)):
                after = mean(on_slices(eyes, read_mesh(m.folder / now.file, now.sha256), key), EDGE)
                said["sharpen"] |= {f"{EDGE}_before": before, EDGE: after}
        except StepRefused as error:
            said["sharpen"] = {"refused": error.code, "detail": error.detail}
    e = m.run.evidence(key)
    cut = set(e.slices.tolist()) & set(e.scan_ends)
    if cut and references.source_of(key):
        end = "first" if min(e.scan_ends) in cut else "last"
        try:
            verdict, kept = m.apply(i, [step("complete", end=end)], part="rest", keep_modelled=True)
            said["complete"] = {"decision": verdict.decision, "reasons": verdict.reasons}
        except StepRefused as error:
            said["complete"] = {"refused": error.code, "detail": error.detail}
    return said


def numbers(eyes, run, m, i, key, truth, label):
    """Before and now, against every series, and against the truth if there is one."""
    kept = m.state.parts.get(i, {}).get(MAIN)
    pair = {"before": run.measured(key)}
    if kept:
        pair["now"] = read_mesh(m.folder / kept.file, kept.sha256)
    out = {}
    for name, mesh in pair.items():
        found = {}
        for v in eyes.series:
            try:
                rows = on_slices(eyes, mesh, key, v.id)
            except NotShown:
                continue
            found[v.id] = {
                "direction": v.direction, "built_from": v.source, "slices": len(rows),
                **{n: mean(rows, n) for n in ("outline_mean_mm", "outline_overlap_pct", EDGE,
                                              "edge_mean_by_chance_mm", "edge_found_pct")},
            }  # fmt: skip
        out[name] = {"series": found}
        if truth is not None and label is not None:
            alone = truth.with_data(np.where(truth.data == label, label, 0).astype(np.uint8))
            thin = displayed(alone, [label])[label]
            side = 1.5 * max(truth.spacing)
            error = surface_error(mesh, thin, slice_normal(truth), side)
            wrong = (revoxelise(mesh, truth) != (truth.data == label)).sum() * np.prod(truth.spacing)
            area = np.linalg.norm(thin.area_vectors(), axis=1).sum()
            out[name]["truth"] = {k: round(error[k], 3) for k in ("mean", "p95", "max")}
            out[name]["truth"]["wrong"] = round(float(wrong / area), 3)
    return out


def pictures(eyes, run, m, out, is_ct):
    given, every = {}, {}
    for i, key in m.state.ids.items():
        kept = m.state.parts.get(i, {})
        if MAIN not in kept:
            continue
        mesh = read_mesh(m.folder / kept[MAIN].file, kept[MAIN].sha256)
        given[i] = every[i] = (mesh, key, "surface")
    names = sorted(given, key=lambda i: -given[i][0].points[:, 2].mean())
    looks = []
    some = {i: given[i] for i in names[:8]}
    if some:
        looks.append(("montage", lambda: eyes.montage(some, scan=True)))
        looks += [
            (f"slice-{v.id}-{v.direction}", lambda v=v: eyes.slice(some, series=v.id, scan=True))
            for v in eyes.series
        ]
        looks.append(("simulated", lambda: eyes.slice(some, scan=True, simulated=True)))
        for side in ("front", "right_side"):
            looks.append((f"shadow-{side}", lambda side=side: eyes.shadow(some, side=side, scan=True)))
    for i in names[1:4]:
        one, key = {i: given[i]}, given[i][1]
        for side in ("back", "left_side", "head"):
            looks.append((f"{key}-{side}", lambda one=one, side=side: eyes.surface(one, side=side)))
        looks.append(
            (f"{key}-support", lambda one=one: eyes.surface(one, side="left_side", classes=True))
        )
    rows = {}
    for name, look in looks:
        try:
            picture, rows[name] = look()
        except NotShown as error:
            rows[name] = {"not_shown": error.code}
            continue
        (out / f"{name}.png").write_bytes(picture.png())
    return rows


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--only", nargs="*", default=[])
    p.add_argument("--truth", type=Path)
    p.add_argument("--labels", nargs="*", default=[], help="KEY=N, the label in the truth")
    a = p.parse_args()
    run, start = RunFolder(a.run), time.monotonic()
    keys = [k for k in run.shown() if references.source_of(k) and (not a.only or k in a.only)]
    if not keys:
        raise SystemExit("no structure of this run has a reference shape")
    shutil.rmtree(a.out / "work", ignore_errors=True)
    a.out.mkdir(parents=True, exist_ok=True)
    m = Modelling.create(
        a.out / "work", run, {f"s{n}": k for n, k in enumerate(keys, 1)},
        made_by="fixed program", opened_by="end_to_end",
    )  # fmt: skip
    eyes = Eyes(run)
    is_ct = any(v.source and v.modality == "CT" for v in eyes.series)
    truth = covered(slices_last(load_nifti(a.truth)), run.labels) if a.truth else None
    labels = {k: int(v) for k, v in (x.split("=") for x in a.labels)}
    rows = []
    for i, key in m.state.ids.items():
        row = model(m, i, key, is_ct, eyes)
        rows.append(row | numbers(eyes, run, m, i, key, truth, labels.get(key)))
        print(json.dumps(rows[-1]), flush=True)
    merged = merge(run, m.candidate(), a.out / "agent")
    shares = {
        f"{s.key} {part.part}": {
            "decision": part.decision,
            **{k: part.numbers.get(k) for k in ("seen_pct", "between_pct", "inferred_pct", "against_pct",
                                                "change_alone_px", "added_new_px", "roughness_deg",
                                                "roughness_deg_measured", "volume_from_measured_pct")},
        }
        for s in merged.structures for part in s.parts
    }  # fmt: skip
    looks = pictures(eyes, run, m, a.out, is_ct)
    record = {
        "structures": rows, "parts": shares, "counts": merged.counts, "looks": looks,
        "seconds": round(time.monotonic() - start),
    }  # fmt: skip
    (a.out / "numbers.json").write_text(json.dumps(record, indent=1, default=str) + "\n", "utf-8")
    print(json.dumps(merged.counts), record["seconds"], "s")


if __name__ == "__main__":
    main()
