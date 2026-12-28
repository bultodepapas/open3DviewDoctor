"""What the checks say about a vertebra that a reference shape filled between the slices, and the truth.

python reference_rules.py <folder> <out.jsonl> --cases 142 162 209 [--kinds ...] [--jobs 5]
python reference_rules.py - <out.jsonl>            # only the tables

``<folder>`` is that of ``inferred.py``. Kinds of runs:

    whole4.5_0, whole5.5_0.5 ...   perfect outlines, read from the thin mask on slices so many mm apart (pixel
                                   0.67 mm); the second number moves the slices by that share of a gap
    model, t2, t1                  the segmentation's outlines, on the simulated and the real thick series

For each lumbar vertebra the pipeline's own surface and several settings of ``fit_reference`` are compared
with the thin mask, asked to predict every second slice, and judged as the tool judges them. Every number
that is compared with a limit is also split into "at" the slices (to within a pixel) and "between" them.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from inferred import LEVELS, SEGMENTED, on_grid  # sets the paths of the other experiments
from modeler import operations, workshop
from spider_run import key_of, table_of

from common import crop, slice_normal, surface_error  # isort: skip
from compare import displayed  # isort: skip

from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume, load_nifti, save_nifti
from trasluz.fuse.register import register
from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface, surface_samples
from trasluz.mesh.voxelise import revoxelise
from trasluz.modeler import holdout, references, rules
from trasluz.modeler.measures import change_alone_mm, signed_change
from trasluz.modeler.records import MAIN, HeldOut, Step
from trasluz.modeler.rundir import RunFolder
from trasluz.modeler.verify import judge_mesh
from trasluz.modeler.workspace import Modelling, checked
from trasluz.run import run_study

PIXEL = 0.67
KINDS = ("whole4.5_0", "whole4.5_0.5", "whole5.5_0", "whole5.5_0.5", "model", "t2", "t1")
SETTINGS = {
    "default": {},
    "share_0.8": {"share": 0.8},
    "share_1": {"share": 1.0},
    "reach_1": {"reach": 1.0},
    "share_1_modes_24_tol_2": {"share": 1.0, "modes": 24, "tolerance_mm": 2.0},
}


def grid_like(thin, gap, moved):
    """An empty stack over a thin one: the same directions, pixels of 0.67 mm, slices ``gap`` apart."""
    size = np.array(thin.shape) * thin.spacing
    pitch = np.array([PIXEL, PIXEL, gap])
    shape = np.floor(size / pitch).astype(int) - (0, 0, 1)
    affine = np.eye(4)
    affine[:3, :3] = thin.affine[:3, :3] / np.array(thin.spacing) * pitch
    affine[:3, 3] = thin.index_to_patient((np.array([0.5, 0.5, 0.5 + moved]) * pitch) / thin.spacing - 0.5)
    return Volume(np.zeros(shape, np.uint8), affine)


def given(folder, kind):
    """(image, labels, table, {level: key}, movement into the frame of the truth)."""
    truth = load_nifti(folder / "truth.nii.gz")
    move = np.eye(4)
    if kind.startswith("whole"):
        gap, moved = map(float, kind[5:].split("_"))
        grid = grid_like(truth, gap, moved)
        labels = grid.with_data(on_grid(truth, grid))
        thin = load_nifti(folder / "thin.nii.gz")
        at = np.rint(thin.patient_to_index(grid.index_to_patient(np.argwhere(np.ones(grid.shape, bool))))).astype(int)
        at = np.clip(at, 0, np.array(thin.shape) - 1)
        image = grid.with_data(thin.data[tuple(at.T)].reshape(grid.shape).astype(np.float32))
        known = [int(v) for v in np.unique(labels.data) if v and (labels.data == v).sum() > 400]
        labels = labels.with_data(np.where(np.isin(labels.data, known), labels.data, 0).astype(labels.data.dtype))
        table = table_of(known)
        keys = {v: key_of(v) for v in LEVELS if key_of(v) in {s.key for s in table.structures}}
        return truth, image, labels, table, keys, move
    source = folder / SEGMENTED[kind]
    image, labels = load_nifti(source / "image.nii.gz"), load_nifti(source / "spine/labels.nii.gz")
    table = StructureTable.model_validate_json((source / "spine/structures.json").read_text())
    if kind != "model":
        where = register(image, load_nifti(folder / "thin.nii.gz"), labels.data > 0)
        if not where.accepted:
            raise RuntimeError(f"{folder.name} {kind}: the thin series cannot be laid over it")
        move = where.matrix
    table = StructureTable(structures=[s for s in table.structures if s.group in ("bone", "disc", "nerve")])
    # Which of its vertebrae is which of the truth.
    there, keys = on_grid(Volume(truth.data, np.linalg.inv(move) @ truth.affine), labels), {}
    for v in LEVELS:
        size = np.bincount(labels.data[there == v].astype(int), minlength=512)
        best = max((s for s in table.structures if s.key.startswith("vertebrae")), key=lambda s: size[s.label])
        if size[best.label] > 1000:
            keys[v] = best.key
    image = image.with_data(image.data.astype(np.float32))
    known = [s.label for s in table.structures]
    labels = labels.with_data(np.where(np.isin(labels.data, known), labels.data, 0).astype(np.uint8))
    return truth, image, labels, table, keys, move


def split(mesh, measured, e):
    """The numbers of ``measures.surface_numbers`` that have a limit, at the slices and between them."""
    px, gap = e.pixel_mm, e.interval_mm
    points, _ = surface_samples(mesh, max(2 * px, gap / 2))
    height = e.mask.patient_to_index(points)[:, 2]
    near = np.abs(height - np.rint(height)) * e.mask.spacing[2] <= min(px, 0.5 * e.mask.spacing[2])
    added, removed = e.distance_to_evidence(points)
    moved = distance_to_surface(points, measured)
    change = signed_change(points, measured)
    # The gaps before the first and after the last slice that shows the structure.
    end = (height < e.slices[0]) | (height > e.slices[-1])
    out = {}
    for name, some in (("at", near), ("between", ~near & ~end), ("ends", ~near & end)):
        if not some.any():
            continue
        out[name] = {
            "added_px": float(added[some].max()) / px, "removed_px": float(removed[some].max()) / px,
            "added_new_px": float(np.minimum(added, moved)[some].max()) / px,
            "removed_new_px": float(np.minimum(removed, moved)[some].max()) / px,
            "change_alone_px": change_alone_mm(points, np.where(some, change, 0.0), e)[0] / px,
            "change_max_mm": float(np.abs(change[some]).max()),
            "change_p99_mm": float(np.percentile(np.abs(change[some]), 99)),
        }  # fmt: skip
    return out


def one_run(task):
    root, case, kind = task
    folder, rows = Path(root) / str(case), []
    work = Path(tempfile.mkdtemp(prefix="reference-rules-"))
    try:
        truth, image, labels, table, keys, move = given(folder, kind)
        box = work / "given"
        box.mkdir()
        save_nifti(image, box / "image.nii.gz")
        save_nifti(labels, box / "labels.nii.gz")
        (box / "structures.json").write_text(table.model_dump_json(), encoding="utf-8")
        done = run_study(box / "image.nii.gz", work / "run", labels_path=box / "labels.nii.gz",
                         table_path=box / "structures.json")  # fmt: skip
        if done.status != "complete":
            raise RuntimeError(f"the run is {done.status}: {done.reason}")
        run = RunFolder(work / "run")
        m = Modelling.create(work / "ws", run, {f"s{v}": k for v, k in keys.items()},
                             made_by="experiment", opened_by="x")  # fmt: skip
        thin = crop(truth.with_data(truth.data.astype(np.uint8)))
        true = displayed(thin, [int(v) for v in np.unique(thin.data) if v])
        for v, key in keys.items():
            if key in run.shown() and v in true and references.shape_for(key) is not None:
                rows += one_vertebra(m, run, v, key, thin, true[v], move, work, {"case": case, "kind": kind, "v": v})
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return rows


def one_run_or_why(task):
    try:
        return one_run(task)
    except RuntimeError as error:
        return f"{task[1]} {task[2]}: {error}"


def fitted_once(piece):
    """Settings that differ only in how the fitted shape is used need one fit. For one vertebra."""
    known, held, way = {}, {}, ORIGINAL

    def fitted(p, modes, edges):
        if (id(p), modes, edges) not in known:
            known[id(p), modes, edges] = way(p, modes, edges)
        return known[id(p), modes, edges]

    operations._fitted = fitted
    return lambda phase: held.setdefault(phase, workshop._held_out(piece, phase))


ORIGINAL = operations._fitted


def one_vertebra(m, run, v, key, thin, true, move, work, about):
    name, box = f"s{v}", work / f"box-{v}"
    box.mkdir()
    m._fill(box, [name], {"kind": "operations", "structure": name, "operations": checked([{"name": "fit_reference"}])})
    workshop.BOX, workshop.case = box, "full"
    piece, e, measured = workshop.load(name), run.evidence(key), run.measured(key)
    normal, side = slice_normal(thin), 1.5 * max(thin.spacing)
    area = np.linalg.norm(true.area_vectors(), axis=1).sum()

    def errors(mesh):
        there = TriangleMesh(mesh.points @ move[:3, :3].T + move[:3, 3], mesh.triangles)
        wrong = (revoxelise(there, thin) != (thin.data == v)).sum() * np.prod(thin.spacing)
        found = surface_error(there, true, normal, side)
        return {k: found[k] for k in ("mean", "p95", "max")} | {"wrong": float(wrong / area)}

    scan = [int(k) for k in e.scan_ends]
    about = {
        **about, "key": key, "pixel_mm": e.pixel_mm, "interval_mm": e.interval_mm, "slices": len(e.slices),
        "cut": bool(set(e.slices.tolist()) & set(scan)),
    }  # fmt: skip
    theirs = m._pipeline_score(name) if len(e.slices) >= holdout.MIN_SLICES else None
    rows = [{**about, "way": "pipeline", **errors(measured), "held": theirs and theirs.error_mm}]
    hidden = fitted_once(piece)
    for way, given_ in SETTINGS.items():
        try:
            mesh = TriangleMesh(*workshop.run(piece, "fit_reference", **given_))
        except (operations.Refused, ValueError) as error:
            rows.append({**about, "way": way, "refused": str(error)})
            continue

        def build(phase, given_=given_):
            try:
                return TriangleMesh(*workshop.run(hidden(phase), "fit_reference", **given_))
            except (operations.Refused, ValueError):
                return None

        held = holdout.compare(e, build)
        test = held and HeldOut(error_mm=held.error_mm, pipeline_error_mm=theirs and theirs.error_mm)
        steps = [Step(script="fit_reference", sha256="0" * 64)]
        now = judge_mesh(run, key, MAIN, "surface", mesh, history=steps, held_out=test)
        # The table alone, as it was before version 4 of the rules.
        asked, rules.hidden_slices_decide = rules.hidden_slices_decide, lambda *_: False
        try:
            before = judge_mesh(run, key, MAIN, "surface", mesh, history=steps, held_out=test)
        finally:
            rules.hidden_slices_decide = asked
        rows.append({
            **about, "way": way, **errors(mesh), "held": held and held.error_mm, "decision": before.decision,
            "reasons": before.reasons, "numbers": before.numbers, "split": split(mesh, measured, e),
            "version_4": [now.decision, now.reasons],
        })  # fmt: skip
    return rows


# -- the tables ------------------------------------------------------------------------------

#: How far a part may lie from the pipeline's surface where the hidden slices decide, in slice intervals (or 2
#: pixels, the larger): the limit that a measured part has already.
CEILING = 0.5
LIMITED = ("added_px", "removed_px", "change_alone_px")
MOVED = {"added_max_px", "removed_max_px", "change_alone_px"}


def proposed(row, theirs, ceiling):
    """Version 4 of the rules, from a row's numbers: (decision, reasons). With another ceiling it says
    what that one would do. On the slices and past the last ones the limits stay;
    between them the hidden slices decide, up to a ceiling."""
    if row["decision"] != "rejected":
        return row["decision"], row["reasons"]
    if ceiling == CEILING and "version_4" in row:
        return row["version_4"]
    n, ends, m = row["numbers"], row["split"].get("ends", {}), rules.MODELLED
    still = {c.reason for c in rules.checks(n, "surface") if c.number not in MOVED and over(n[c.number], c.show)}
    still |= set(row["reasons"]) - {"added", "removed", "local_change"}
    limits = zip(LIMITED, (m["surface_px"], m["surface_px"], m["alone_px"]), strict=True)
    if any(over(ends.get(name, 0.0), limit) for name, limit in limits):
        still.add("past_the_last_slice")
    if over(n["outline_max_px"], m["surface_px"]):
        still.add("off_the_slices")
    if row["held"] is None or theirs["held"] is None or row["held"] > theirs["held"]:
        still.add("not_better_at_hidden_slices")
    if n["change_max_mm"] > max(ceiling * row["interval_mm"], rules.KEEP["change_px"] * row["pixel_mm"]):
        still.add("too_far_from_the_measured_surface")
    return ("rejected", sorted(still)) if still else ("modelled", ["filled_from_reference"])


def over(value, limit):
    return limit is not None and abs(value) > limit


def pairs(rows):
    """(pipeline's row, the row of one setting) for every vertebra."""
    theirs = {(r["case"], r["kind"], r["v"]): r for r in rows if r["way"] == "pipeline"}
    return [(theirs[r["case"], r["kind"], r["v"]], r) for r in rows if r["way"] != "pipeline" and "split" in r]


def report(rows, ceiling, only):
    found = [(p, r) for p, r in pairs(rows) if r["way"] in only]
    print("| Case, kind, level | Way | Error to the truth, mm: pipeline, part | At hidden slices, mm: pipeline, part "
          "| By the table alone | On the slices, px | Between them, px: added, removed, alone | Past the last ones, px "
          "| Furthest from the pipeline's, mm | Version 4 |")  # fmt: skip
    print("| --- " * 10 + "|")
    for p, r in found:
        s, n = r["split"], r["numbers"]
        three = ["/".join(f"{s[w][k]:.1f}" for k in LIMITED) if w in s else "–" for w in ("between", "ends")]
        held = "–" if None in (p["held"], r["held"]) else f"{p['held']:.2f}, {r['held']:.2f}"
        now, then = ((d, " ".join(w)) for d, w in ((r["decision"], r["reasons"]), proposed(r, p, ceiling)))
        print(f"| {r['case']} {r['kind']} {r['v']} | {r['way']} | {p['mean']:.2f}, {r['mean']:.2f} | {held} "
              f"| {now[0]}: {now[1]} | {n['outline_max_px']:.1f} | {three[0]} | {three[1]} "
              f"| {n['change_max_mm']:.1f} | {then[0]}: {then[1]} |")  # fmt: skip
    print("\n| Kind | Way | Vertebrae | Closer to the truth | Better at hidden slices | of these, closer to the truth "
          "| Shown by the table alone | of these, worse | Shown by version 4 | of these, worse | by more than 0.05 mm "
          "| Change of the error, all shown by version 4, median, mm |")  # fmt: skip
    print("| --- " * 12 + "|")
    for kind, way in sorted({(r["kind"], r["way"]) for _, r in found}) + [("all", w) for w in only]:
        some = [(p, r) for p, r in found if r["way"] == way and kind in (r["kind"], "all")]
        if not some:
            continue
        better = [(p, r) for p, r in some if None not in (p["held"], r["held"]) and r["held"] <= p["held"]]
        now = [(p, r) for p, r in some if r["decision"] != "rejected"]
        then = [(p, r) for p, r in some if proposed(r, p, ceiling)[0] != "rejected"]
        worse = [sum(r["mean"] > p["mean"] + d for p, r in x) for x, d in ((now, 0), (then, 0), (then, 0.05))]
        closer = [sum(r["mean"] < p["mean"] for p, r in x) for x in (some, better)]
        change = f"{np.median([r['mean'] - p['mean'] for p, r in then]):+.3f}" if then else "–"
        print(f"| {kind} | {way} | {len(some)} | {closer[0]} | {len(better)} | {closer[1]} | {len(now)} | {worse[0]} "
              f"| {len(then)} | {worse[1]} | {worse[2]} | {change} |")  # fmt: skip


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--cases", type=int, nargs="+", default=[])
    parser.add_argument("--kinds", nargs="+", default=KINDS)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--ceiling", type=float, default=CEILING, help="in slice intervals")
    parser.add_argument("--ways", nargs="+", default=tuple(SETTINGS), help="settings to show")
    args = parser.parse_args()
    if args.cases and references.shape_for("vertebrae_L3") is None:
        parser.error(f"{references.FOLDER} must name the folder with the reference shape")
    tasks = [(str(args.folder), c, k) for k in args.kinds for c in args.cases]
    if tasks:
        with Pool(args.jobs) as pool:
            for rows in pool.imap_unordered(one_run_or_why, tasks):
                if isinstance(rows, str):
                    print(rows, flush=True)
                    continue
                with args.out.open("a", encoding="utf-8") as f:
                    f.writelines(json.dumps(r) + "\n" for r in rows)
                print(rows[0]["case"], rows[0]["kind"], len(rows), flush=True)
    report([json.loads(line) for line in args.out.read_text(encoding="utf-8").splitlines()], args.ceiling, args.ways)


if __name__ == "__main__":
    main()
