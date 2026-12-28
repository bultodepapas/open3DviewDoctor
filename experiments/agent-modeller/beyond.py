"""How close the parts past the edge of the scan come to the truth, on public scans that were cut on purpose.

python beyond.py <folder> <out.jsonl> --cases 142 162 209 [--kinds whole5.5_0 t2] [--jobs 3]
python beyond.py - <out.jsonl>            # only the table

``<folder>`` and the kinds are those of ``reference_rules.py``. The sagittal stack loses its outer slices:

    one15, one25    on one side everything further than 15 or 25 mm from the middle of the spine; the
                    other side stays whole. Both sides in turn
    both25          on both sides

Then ``ghost`` and ``complete`` continue every lumbar vertebra that the new edge cuts, and what they draw is
compared with the thin mask beyond that edge. ``nothing`` is what the model shows without them.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from multiprocessing import Pool
from pathlib import Path

import inferred  # noqa: F401 - sets the paths of the other experiments
import numpy as np
from modeler import operations, reference, workshop
from reference_rules import given

from trasluz.core.volume import Volume, save_nifti
from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface, surface_samples
from trasluz.mesh.voxelise import revoxelise
from trasluz.modeler.rundir import RunFolder
from trasluz.modeler.verify import judge_mesh
from trasluz.modeler.workspace import Modelling, checked
from trasluz.run import run_study

CUTS = {"one15": (15, None), "one25": (25, None), "both25": (25, 25)}
#: Slice intervals over which a part forgets the outline of the cut face. 0.5 was chosen on 142, 162 and 209.
FADES = (0.5, 1.0, 2.0)
WAYS = {
    "ghost": ("ghost", {}, "ghost"),
    "ghost40": ("ghost", {"length_mm": 40.0}, "ghost"),
    **{f"{basis} {fade}": ("complete", {"basis": basis, "length_mm": 60.0}, "completion")
       for basis in ("reference_shape", "symmetry") for fade in FADES},
}  # fmt: skip
#: Vertebrae with less than this beyond the edge are left out.
SMALL_MM3 = 200.0


def cut(volume, low, high):
    affine = volume.affine.copy()
    affine[:3, 3] = volume.index_to_patient([0, 0, low])
    return Volume(volume.data[:, :, low:high], affine)


def one_run(task):
    root, case, kind = task
    folder, rows = Path(root) / str(case), []
    truth, image, labels, table, keys, move = given(folder, kind)
    spine = np.isin(labels.data, [s.label for s in table.structures if s.key in keys.values()])
    middle = float(np.median(np.argwhere(spine)[:, 2]))
    pitch, count = labels.spacing[2], labels.shape[2]
    for name, (near, far) in CUTS.items():
        for end in ("first", "last"):
            a = round(middle - near / pitch) if end == "first" else (0 if far is None else round(middle - far / pitch))
            b = round(middle + near / pitch) if end == "last" else (count - 1 if far is None else round(middle + far / pitch))
            a, b = max(a, 0), min(b, count - 1)
            work = Path(tempfile.mkdtemp(prefix="beyond-"))
            try:
                rows += one_cut(work, end, *(cut(x, a, b + 1) for x in (image, labels)), table, keys, truth, move,
                                {"case": case, "kind": kind, "cut": name, "end": end})  # fmt: skip
            finally:
                shutil.rmtree(work, ignore_errors=True)
    return rows


def one_cut(work, end, image, labels, table, keys, truth, move, about):
    box = work / "given"
    box.mkdir()
    save_nifti(image, box / "image.nii.gz")
    here = [s for s in table.structures if (labels.data == s.label).sum() > 100]
    # A few voxels that the cut left of a structure are not in the table, so they may not be in the map.
    named = np.where(np.isin(labels.data, [s.label for s in here]), labels.data, 0)
    labels = labels.with_data(named.astype(labels.data.dtype))
    save_nifti(labels, box / "labels.nii.gz")
    (box / "structures.json").write_text(table.model_copy(update={"structures": here}).model_dump_json(), "utf-8")
    done = run_study(box / "image.nii.gz", work / "run", labels_path=box / "labels.nii.gz",
                     table_path=box / "structures.json")  # fmt: skip
    if done.status != "complete":
        raise RuntimeError(f"the run is {done.status}: {done.reason}")
    run, rows = RunFolder(work / "run"), []
    keys = {v: k for v, k in keys.items() if k in run.shown()}
    m = Modelling.create(work / "ws", run, {f"s{v}": k for v, k in keys.items()}, made_by="experiment", opened_by="x")
    edge = -0.5 if end == "first" else labels.shape[2] - 0.5
    for v, key in keys.items():
        # The thin mask, in the frame of the series, and what of it lies past the edge.
        held = np.argwhere(truth.data == v)
        spare = np.ceil(np.array(6.0) / truth.spacing).astype(int)
        low = np.maximum(held.min(axis=0) - spare, 0)
        high = np.minimum(held.max(axis=0) + spare + 1, truth.shape)
        affine = np.linalg.inv(move) @ truth.affine
        affine[:3, 3] = (np.linalg.inv(move) @ np.append(truth.index_to_patient(low), 1))[:3]
        thin = Volume(truth.data[tuple(map(slice, low, high))] == v, affine)
        places = labels.patient_to_index(thin.index_to_patient(np.argwhere(np.ones(thin.shape, bool))))[:, 2]
        out = (places < edge if end == "first" else places > edge).reshape(thin.shape)
        there, cell = thin.data & out, float(np.prod(thin.spacing))
        if there.sum() * cell < SMALL_MM3:
            continue
        reach = np.abs(places.reshape(thin.shape)[there] - edge).max() * labels.spacing[2]
        folder = work / f"box-{v}"
        folder.mkdir()
        job = {"kind": "operations", "structure": f"s{v}", "operations": checked([{"name": "complete"}])}
        m._fill(folder, [f"s{v}"], job)
        workshop.BOX, workshop.case = folder, "full"
        piece_of = laid_once(f"s{v}")
        row = about | {"v": v, "true_mm3": there.sum() * cell, "true_reach_mm": float(reach)}
        for way, (operation, settings, role) in WAYS.items():
            piece = piece_of()
            if role == "completion":
                reference.FADE = float(way.split()[1])
            try:
                mesh = TriangleMesh(*workshop.run(piece, operation, end=end, **settings))
            except (operations.Refused, ValueError) as error:
                rows.append(row | {"way": way, "refused": str(error)})
                continue
            verdict = judge_mesh(run, key, "more", role, mesh)
            drawn = revoxelise(mesh, thin) & out
            points, _ = surface_samples(mesh, 1.0)
            # Of the part's own surface, all but its cut face.
            depth = np.abs(labels.patient_to_index(points)[:, 2] - edge) * labels.spacing[2]
            true = thin.index_to_patient(np.argwhere(there & ~inner(there)))
            rows.append(row | {
                "way": way, "decision": verdict.decision, "reasons": verdict.reasons, "facts": piece.facts,
                "mm3": drawn.sum() * cell, "dice": 2 * float((drawn & there).sum() / (drawn.sum() + there.sum())),
                "right": float((drawn & there).sum() / max(drawn.sum(), 1)),
                "covered": float((drawn & there).sum() / there.sum()),
                "missed_mm": float(np.where(drawn[there & ~inner(there)], 0, distance_to_surface(true, mesh)).mean()),
                "reach_mm": float(depth.max()),
            })  # fmt: skip
    return rows


def laid_once(name):
    """The fades differ only after the whole surface was laid over the structure: do that once."""
    known = {}

    def once(way):
        def found(piece, *given):
            if way not in known:
                known[way] = way(piece, *given)
            return known[way]

        return found

    operations._fitted, operations._from_mirror = once(FITTED), once(MIRRORED)
    return lambda: workshop.load(name)


FITTED, MIRRORED = operations._fitted, operations._from_mirror


def inner(mask):
    """Cells whose six neighbours are in the mask too."""
    p = np.pad(mask, 1)
    held = p.copy()
    for axis in range(3):
        held &= np.roll(p, 1, axis) & np.roll(p, -1, axis)
    return held[1:-1, 1:-1, 1:-1]


def report(rows):
    print("| Kind | Cut | Way | Vertebrae | Drawn | Accepted | Dice with the truth beyond the edge, median (lowest) "
          "| Share of the part that is right | Share of the truth covered | Reach, mm: part, truth |")  # fmt: skip
    print("| --- " * 10 + "|")
    for kind, name, way in sorted({(r["kind"], r["cut"], r["way"]) for r in rows}):
        some = [r for r in rows if (r["kind"], r["cut"], r["way"]) == (kind, name, way)]
        made = [r for r in some if "dice" in r]
        if not made:
            print(f"| {kind} | {name} | {way} | {len(some)} | 0 |" + " – |" * 5)
            continue
        mid = {k: np.median([r[k] for r in made]) for k in ("dice", "right", "covered", "reach_mm", "true_reach_mm")}
        print(f"| {kind} | {name} | {way} | {len(some)} | {len(made)} | {sum(r['decision'] != 'rejected' for r in made)} "
              f"| {mid['dice']:.2f} ({min(r['dice'] for r in made):.2f}) | {mid['right']:.2f} | {mid['covered']:.2f} "
              f"| {mid['reach_mm']:.0f}, {mid['true_reach_mm']:.0f} |")  # fmt: skip


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--cases", type=int, nargs="+", default=[])
    parser.add_argument("--kinds", nargs="+", default=("whole5.5_0", "t2"))
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    tasks = [(str(args.folder), c, k) for k in args.kinds for c in args.cases]
    if tasks:
        with Pool(args.jobs) as pool:
            for rows in pool.imap_unordered(one_run, tasks):
                with args.out.open("a", encoding="utf-8") as f:
                    f.writelines(json.dumps(r) + "\n" for r in rows)
                print(rows[0]["case"], rows[0]["kind"], len(rows), flush=True)
    report([json.loads(line) for line in args.out.read_text(encoding="utf-8").splitlines()])


if __name__ == "__main__":
    main()
