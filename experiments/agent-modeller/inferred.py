"""How right inferred parts are, and how often a wrong one is refused, on public scans with truth.

python inferred.py <folder> <out.jsonl> --cases 5 7 --kinds cut0 cut1 cut2 model [--jobs 3]

``<folder>/CASE`` holds ``truth.nii.gz`` (the dataset's outlines of a thin T2 series, about 1 mm) and
``sag/image.nii.gz``, a sagittal stack of thick slices cut from that series, with ``sag/spine``, what the
pipeline's segmentation makes of the stack. If there is ``ax`` too, with ``motion.json``, it is asked as a
second series. ``experiments/thick-slice`` makes such stacks. Two questions, two kinds of runs:

    cut0..2  the outlines are perfect, but of every vertebra one process was taken away before the
             pipeline saw it (spinous, left, right in turn): something is missing for certain
    model    the outlines are those of the segmentation: what it really misses is small
    t2, t1   the same on the real thick series of the same patient (``<folder>/CASE/t2``, ``t1``, with
             ``thin.nii.gz``, over which they are laid first). The images are not simulated either

Each operation is asked for its two largest pieces, and the checks judge them as they do in the tool.
Then parts are spoiled on purpose: moved, made larger, mirrored to the other side, or a lump put
somewhere on the bone. ``right`` is the share of a part's volume outside the measured surface that lies in
the true vertebra; ``off_mm`` how far the part's own surface is from the true one.

``drawn`` is no language model. It is a stand-in: an ellipsoid with the place, size and directions of the
reference shape's piece, shrunk to the size a drawn part may have.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "studio"), str(Path(__file__).parent)]
from modeler import infer, meshes, operations, reference, workshop
from spider_run import key_of, table_of

from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume, load_nifti, save_nifti
from trasluz.fuse.register import register
from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import surface_samples
from trasluz.mesh.voxelise import revoxelise
from trasluz.modeler import inferred, references
from trasluz.modeler.evidence import slices_last
from trasluz.modeler.measures import signed_change
from trasluz.modeler.records import Basis
from trasluz.modeler.rules import INFERRED_BY
from trasluz.modeler.rundir import RunFolder
from trasluz.modeler.verify import judge_mesh
from trasluz.modeler.workspace import Modelling
from trasluz.run import run_study

LEVELS = (1, 2, 3, 4, 5)
#: Kinds of runs whose outlines come from the segmentation, and the series of each.
SEGMENTED = {"model": "sag", "t2": "t2", "t1": "t1"}
#: A basis agrees with a cell that it holds or that is at most this far from it, in mm. The first is
#: the rule; the others are recorded so that other rules can be tried on the same parts.
WITHIN_MM = (0.0, 0.5, 1.0, 1.5, 2.0)
WAYS = (
    ("infer_reference", {}), ("infer_symmetry", {}),
    ("infer_neighbour", {"neighbour": "above"}), ("infer_neighbour", {"neighbour": "below"}),
)  # fmt: skip


def on_grid(volume, grid):
    """The labels of one map on the voxels of another, by the nearest voxel."""
    index = np.stack(np.meshgrid(*map(np.arange, grid.shape), indexing="ij"), -1).reshape(-1, 3)
    at = np.rint(volume.patient_to_index(grid.index_to_patient(index))).astype(int)
    ok = ((at >= 0) & (at < volume.shape)).all(axis=1)
    out = np.zeros(len(at), np.uint8)
    out[ok] = volume.data[tuple(at[ok].T)]
    return out.reshape(grid.shape)


def processes(truth):
    """(vertebra, name) to the voxels of a process: behind the canal, or well to a side of it."""
    canal, out = truth.index_to_patient(np.argwhere(truth.data == 100)), {}
    for v in range(1, 8):
        at = np.argwhere(truth.data == v)
        if len(at) < 2000:
            continue
        p = truth.index_to_patient(at)
        near = canal[np.abs(canal[:, 2] - np.median(p[:, 2])) < 8]
        if len(near) < 50:
            continue
        front, back = np.percentile(near[:, 1], [5, 95])
        side = p[:, 0] - near[:, 0].mean()
        for name, ok in (
            ("spinous", (p[:, 1] > back + 8) & (np.abs(side) < 12)),
            ("left", (side > 20) & (p[:, 1] > front)),
            ("right", (side < -20) & (p[:, 1] > front)),
        ):
            out[v, name] = np.zeros(truth.shape, bool)
            out[v, name][tuple(at[ok].T)] = True
    return out


def prepared(folder, kind, out):
    """A finished run. Returns it with, per vertebra of the truth, its key and what was cut off."""
    source = folder / SEGMENTED.get(kind, "sag")
    truth, image = load_nifti(folder / "truth.nii.gz"), load_nifti(source / "image.nii.gz")
    cut = {}
    if kind in SEGMENTED:
        labels = load_nifti(source / "spine/labels.nii.gz")
        table = StructureTable.model_validate_json((source / "spine/structures.json").read_text())
        if kind != "model":
            # The person moved between the series: the truth goes where this one has the same tissue.
            where = register(image, load_nifti(folder / "thin.nii.gz"), labels.data > 0)
            if not where.accepted:
                raise RuntimeError(f"{folder.name} {kind}: the thin series cannot be laid over it")
            truth = Volume(truth.data, np.linalg.inv(where.matrix) @ truth.affine)
        rows = [s for s in table.structures if s.group in ("bone", "disc", "nerve")]
        there, keys = on_grid(truth, labels), {}
        for v in LEVELS:
            size = np.bincount(labels.data[there == v].astype(int), minlength=512)
            best = max((s for s in rows if s.key.startswith("vertebrae")), key=lambda s: size[s.label])
            if size[best.label] > 1000:
                keys[v] = best.key
        table = StructureTable(structures=rows)
    else:
        data = on_grid(truth, image)
        whole, parts = data.copy(), processes(truth)
        for v in LEVELS:
            name = ("spinous", "left", "right")[(v + int(kind[3:])) % 3]
            if (v, name) in parts:
                cut[v] = (name, parts[v, name])
                gone = on_grid(truth.with_data(parts[v, name].astype(np.uint8)), image) > 0
                data[gone & (whole == v)] = 0
        labels = image.with_data(data)
        table = table_of([int(v) for v in np.unique(data) if v and (data == v).sum() > 400])
        keys = {v: key_of(v) for v in LEVELS if key_of(v) in {s.key for s in table.structures}}
    known = [s.label for s in table.structures]
    labels = labels.with_data(np.where(np.isin(labels.data, known), labels.data, 0).astype(np.uint8))
    given = out / "given"
    given.mkdir(parents=True)
    save_nifti(image.with_data(image.data.astype(np.float32)), given / "image.nii.gz")
    save_nifti(labels, given / "labels.nii.gz")
    (given / "structures.json").write_text(table.model_dump_json(), encoding="utf-8")
    done = run_study(given / "image.nii.gz", out / "run", labels_path=given / "labels.nii.gz",
                     table_path=given / "structures.json")  # fmt: skip
    if done.status != "complete":
        raise RuntimeError(f"the run is {done.status}: {done.reason}")
    return RunFolder(out / "run"), truth, keys, cut


def second(folder, run, keys, kind):
    """The axial stack as a second series, laid over the first by the movement that was simulated."""
    if kind in ("t2", "t1") or not (folder / "ax/spine/labels.nii.gz").is_file():
        return []
    labels, image = (load_nifti(folder / "ax" / n) for n in ("spine/labels.nii.gz", "image.nii.gz"))
    table = StructureTable.model_validate_json((folder / "ax/spine/structures.json").read_text())
    data = np.zeros(labels.shape, np.uint8)
    for s in table.structures:
        if s.key in {run.structure(k).key for k in run.shown()}:
            data[labels.data == s.label] = run.structure(s.key).label
    moved = np.array(json.loads((folder / "motion.json").read_text())["ax"])
    points = run.measured(keys[3]).points
    here = run.structure(keys[3]).label

    def overlap(matrix):
        at = np.rint(labels.patient_to_index(points @ matrix[:3, :3].T + matrix[:3, 3])).astype(int)
        at = np.clip(at, 0, np.array(labels.shape) - 1)
        return (data[tuple(at.T)] == here).mean()

    matrix = max((moved, np.linalg.inv(moved)), key=overlap)
    axis = inferred._thick_axis(labels)
    return [inferred.Other(slices_last(image, axis), slices_last(labels.with_data(data), axis), matrix)]


def lumps(mask, step):
    """mm3 of each connected piece of a mask that is more than a sheet: at least about 2 mm thick."""
    core, count = ndimage.label(ndimage.distance_transform_edt(np.pad(mask, 1), sampling=step)[1:-1, 1:-1, 1:-1] >= 1)
    if not count:
        return []
    far, at = ndimage.distance_transform_edt(core == 0, sampling=step, return_indices=True)
    size = np.bincount(core[tuple(at)][mask & (far <= 1.5)], minlength=count + 1)[1:] * float(np.prod(step))
    return sorted((round(float(x), 1) for x in size if x >= infer.SMALL_MM3), reverse=True)


class Truth:
    """One true vertebra, and the measured surface of it."""

    def __init__(self, truth, v, measured, cut):
        at = np.argwhere(truth.data == v)
        more = np.ceil(48 / np.array(truth.spacing)).astype(int)
        low = np.maximum(at.min(axis=0) - more, 0)
        high = np.minimum(at.max(axis=0) + more + 1, truth.shape)
        box = tuple(slice(a, b) for a, b in zip(low, high, strict=True))
        affine = truth.affine.copy()
        affine[:3, 3] = truth.index_to_patient(low)
        self.grid = Volume(truth.data[box] == v, affine)
        solid, step = self.grid.data, self.grid.spacing
        self.away = ndimage.distance_transform_edt(~solid, sampling=step) - ndimage.distance_transform_edt(solid, sampling=step)
        self.away -= np.where(self.away > 0, 0.5, -0.5) * float(np.mean(step))
        self.measured, self.have = measured, revoxelise(measured, self.grid)
        self.cut = None if cut is None else cut[1][box]
        cell = float(np.prod(step))
        apart = ndimage.distance_transform_edt(~self.have, sampling=step)
        missed = self.grid.data & ~self.have
        off = np.abs(self.off(measured.points))
        self.facts = {
            "true_mm3": cell * float(self.grid.data.sum()), "missed_mm3": cell * float(missed.sum()),
            "missed_far_mm3": cell * float((missed & (apart > 1.5)).sum()), "cell_mm3": cell,
            "outline_off_mm": float(off.mean()), "outline_off_p95_mm": float(np.percentile(off, 95)),
            "missed_far": np.flatnonzero(missed & (apart > 1.5)).tolist(),
            "missed_lumps_mm3": lumps(missed & (apart > 1.5), step),
        }  # fmt: skip

    def off(self, points):
        """mm from the true surface, positive outside."""
        at = self.grid.patient_to_index(points).T
        return ndimage.map_coordinates(self.away, at, order=1, mode="nearest")

    def says(self, mesh):
        new = revoxelise(mesh, self.grid) & ~self.have
        points, area = surface_samples(mesh, 1.0)
        out = signed_change(points, self.measured) > 0.5
        far = np.abs(self.off(points[out]))
        order = np.argsort(far)
        share = np.cumsum(area[out][order]) / max(area[out].sum(), 1e-9)
        return {
            "right": float((new & self.grid.data).sum() / max(new.sum(), 1)),
            "off_mm": float(np.average(far, weights=area[out])) if out.any() else None,
            "off_p95_mm": float(far[order][np.searchsorted(share, 0.95)]) if out.any() else None,
            "cells": np.flatnonzero(new).tolist(),
            "right_mm3": self.facts["cell_mm3"] * float((new & self.grid.data).sum()),
            "of_the_cut": None if self.cut is None else float((new & self.cut).sum() / max(self.cut.sum(), 1)),
        }  # fmt: skip


def ball(n=12):
    u, v = np.meshgrid(np.arange(1, n) * np.pi / n, np.arange(2 * n) * np.pi / n, indexing="ij")
    ring = np.stack([np.sin(u) * np.cos(v), np.sin(u) * np.sin(v), np.cos(u)], axis=-1)
    points = np.concatenate([ring.reshape(-1, 3), [[0, 0, 1], [0, 0, -1]]])
    m, j = 2 * n, np.arange(2 * n)
    k, t = (j + 1) % m, []
    for i in range(n - 2):
        a, b = i * m + j, i * m + k
        t += [np.column_stack([a, a + m, b + m]), np.column_stack([a, b + m, b])]
    top, last = len(points) - 2, (n - 2) * m
    t += [np.column_stack([np.full(m, top), j, k]), np.column_stack([np.full(m, top + 1), last + k, last + j])]
    return points, np.concatenate(t)


def outward(points, triangles):
    return TriangleMesh(points, meshes.outward(points, triangles))


def as_drawn(piece, mesh, volume):
    """An ellipsoid where a piece is, of at most this volume, cut as ``workshop.trim`` cuts it."""
    centre, spread = mesh.points.mean(axis=0), np.cov(mesh.points.T)
    size, ways = np.linalg.eigh(spread)
    radii = np.sqrt(3 * size)
    radii *= min(1, (volume / (4 / 3 * np.pi * radii.prod())) ** (1 / 3))
    points, triangles = ball()
    foot = mesh.points[signed_change(mesh.points, measured_of(piece)) < 0.5].mean(axis=0)
    points = points * radii @ ways.T
    way = centre - foot
    points = points + foot + way / np.linalg.norm(way) * min(np.linalg.norm(way), 0.8 * radii.max())
    try:
        return TriangleMesh(*workshop.trim(piece, *_outward(points, triangles)))
    except operations.Refused:
        return None


def measured_of(piece):
    return TriangleMesh(piece.measured_points, piece.measured_triangles)


def _outward(points, triangles):
    return points, meshes.outward(points, triangles)


def spoiled(mesh, measured, seed):
    """Wrong parts, by name. The label of what they rest on stays what it was."""
    centre = measured.points.mean(axis=0)
    away = signed_change(mesh.points, measured)
    foot = mesh.points[away < 0.5].mean(axis=0) if (away < 0.5).any() else mesh.points.mean(axis=0)
    out = {}
    for mm in (6, 10):
        for name, way in (("up", (0, 0, 1)), ("down", (0, 0, -1)), ("aside", (1, 0, 0))):
            out[f"moved_{mm}_{name}"] = TriangleMesh(mesh.points + mm * np.array(way, float), mesh.triangles)
    out["larger"] = TriangleMesh(foot + 1.5 * (mesh.points - foot), mesh.triangles)
    if abs(mesh.points[:, 0].mean() - centre[0]) > 15:
        middle = np.array([2 * centre[0], 0, 0])
        out["mirrored"] = TriangleMesh(mesh.points * [-1, 1, 1] + middle, mesh.triangles[:, ::-1])
    rng = np.random.default_rng(seed)
    volume = infer_volume(mesh)
    points, triangles = ball()
    radius = (3 * volume / 4 / np.pi) ** (1 / 3)
    for n in range(2):
        at = measured.points[rng.integers(len(measured.points))]
        way = at - centre
        way /= np.linalg.norm(way)
        out[f"lump_{n}"] = outward(points * radius + at + 0.7 * radius * way, triangles)
    return out


def infer_volume(mesh):
    a, b, c = mesh.points[mesh.triangles].transpose(1, 0, 2)
    return abs(float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6))


def remembered(piece):
    """Every donor is laid over the structure once; the operations then use what was found."""
    known = {}

    def once(name, way):
        def ask(p, *more):
            if (name, more) not in known:
                try:
                    known[name, more] = way(p, *more)
                except operations.Refused as error:
                    known[name, more] = error
            if isinstance(known[name, more], Exception):
                raise known[name, more]
            return known[name, more]
        return ask

    return {n: once(n, ORIGINAL[n]) for n in ORIGINAL}


ORIGINAL = {n: getattr(operations, n) for n in ("_from_reference", "_from_mirror", "_from_next")}


def donors(piece):
    """Every basis that can be asked about this structure, laid over it."""
    ways = {
        "reference_shape": lambda: operations._from_reference(piece),
        "symmetry": lambda: operations._from_mirror(piece),
        "above": lambda: operations._from_next(piece, "above"),
        "below": lambda: operations._from_next(piece, "below"),
    }
    found = {}
    for name, way in ways.items():
        try:
            found[name] = way()[:2]
        except operations.Refused:
            continue
    return found


def inside_by(places, points, triangles):
    """mm that places lie inside a closed surface, negative outside, cut at 7 mm."""
    low = places.min(axis=0) - 2
    shape = tuple(np.ceil(places.max(axis=0) - low).astype(int) + 3)
    held = reference._inside(points - low, triangles, shape)
    return infer._signed(places, held[tuple(np.rint(places - low).astype(int).T)], points, triangles)


def held_by(bases):
    """mm inside each kind of basis, on cells of 1 mm around all of them: (corner, {kind: field}). The two
    neighbours are one kind: they resemble each other more than either resembles this one."""
    clouds = [b[0] for b in bases.values()]
    low = np.min([c.min(axis=0) for c in clouds], axis=0) - 4
    shape = tuple(np.ceil(np.max([c.max(axis=0) for c in clouds], axis=0) + 4 - low).astype(int) + 1)
    deep = {}
    for name, (points, triangles) in bases.items():
        held = reference._inside(points - low, triangles, shape)
        # Exact to a cell is enough here: the pieces are cut and smoothed afterwards.
        here = np.where(held, ndimage.distance_transform_edt(held) - 0.5, 0.5 - ndimage.distance_transform_edt(~held))
        kind = "neighbour" if name in ("above", "below") else name
        deep[kind] = np.maximum(deep.get(kind, -np.inf), here)
    return low, deep


def agreed(low, deep, votes, room_mm):
    """One closed surface around what at least ``votes`` kinds of bases put there, each made larger by
    ``room_mm``. None: there are not so many."""
    if len(deep) < votes:
        return None
    field = np.sort(list(deep.values()), axis=0)[-votes] + room_mm
    points, triangles = meshes.surface_of(np.pad(field, 1, constant_values=-1.0))
    return points - 1 + low, meshes.outward(points, triangles)


#: Name, kinds of bases that must agree, and by how much each is made larger first.
AGREED = (("two", 2, 0.0), ("two_half", 2, 0.5), ("two_one", 2, 1.0), ("three", 3, 0.0), ("three_one", 3, 1.0))


def closely(piece, mesh, truth, bases):
    """What other rules could look at: agreement with some room, and how good the outline is nearby."""
    cells = infer.cells_of(piece, mesh.points, mesh.triangles)
    own = piece.measured_points
    pick = own[np.random.default_rng(0).permutation(len(own))[:6000]]
    near = pick[np.linalg.norm(pick[:, None] - mesh.points[::4][None], axis=2).min(axis=1) < 12]
    beside = near[np.abs(inside_by(near, mesh.points, mesh.triangles)) > 2.5] if len(near) else near
    out = {"within": {}, "bases_off_mm": {}, "outline_off_near_mm": None}
    for name, (points, triangles) in bases.items():
        if len(cells):
            deep = inside_by(cells, points, triangles)
            out["within"][name] = [round(100 * float((deep >= -mm).mean()), 1) for mm in WITHIN_MM]
        if len(beside) > 20:
            out["bases_off_mm"][name] = float(np.abs(inside_by(beside, points, triangles)).mean())
    if len(beside) > 20:
        out["outline_off_near_mm"] = float(np.abs(truth.off(beside)).mean())
    return out


def one_run(task):
    root, case, kind, whole = task
    folder, rows = Path(root) / str(case), []
    work = Path(tempfile.mkdtemp(prefix="inferred-"))
    try:
        run, truth, keys, cut = prepared(folder, kind, work)
        other = second(folder, run, keys, kind) if 3 in keys else []
        inferred.other_series = lambda _run: other
        m = Modelling.create(work / "ws", run, {f"s{v}": k for v, k in keys.items()},
                             made_by="experiment", opened_by="x")  # fmt: skip
        for v, key in keys.items():
            rows += one_vertebra(m, run, f"s{v}", key, Truth(truth, v, run.measured(key), cut.get(v)),
                                 {"case": case, "kind": kind, "v": v, "cut": cut.get(v, (None,))[0]}, work, whole)  # fmt: skip
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return rows


def one_vertebra(m, run, name, key, truth, about, work, whole):
    box = work / f"box-{name}"
    box.mkdir()
    m._fill(box, [name], {"kind": "support", "structure": name})
    workshop.BOX, workshop.case = box, "full"
    piece = workshop.load(name)
    for n, way in remembered(piece).items():
        setattr(operations, n, way)
    measured = run.measured(key)
    rows, bases = [{**about, "vertebra": truth.facts}], donors(piece)

    def judged(mesh, basis, what, of):
        started = time.monotonic()
        basis = basis.model_copy(update={"agrees": operations.support(piece, mesh.points, mesh.triangles)})
        v = judge_mesh(run, key, "x", "inferred", mesh, basis=basis)
        rows.append({
            **about, "basis": of, "what": what, "decision": v.decision, "reasons": v.reasons,
            "cautions": v.cautions, **truth.says(mesh), "numbers": v.numbers, "agrees": basis.agrees,
            **closely(piece, mesh, truth, bases),
            "seconds": round(time.monotonic() - started, 1),
        })  # fmt: skip

    low, deep = held_by(bases) if bases and not whole else (None, {})
    for shared, votes, room in () if whole else AGREED:
        donor = agreed(low, deep, votes, room)
        for n, (_, points, triangles) in enumerate(infer.missing(piece, *donor, reach_mm=30)[:6] if donor else (), 1):
            # Judged with the limits of "symmetry" on size and reach: there is no rule for it yet.
            judged(TriangleMesh(points, triangles), Basis(kind="symmetry", residual_mm=0), n, shared)

    for op, given in WAYS:
        for which in (1, 2) if whole else range(1, 7):
            try:
                points, triangles = workshop.run(piece, op, which=which, **given)
            except (operations.Refused, ValueError) as error:
                rows.append({**about, "basis": operations.CATALOGUE[op]["basis"], "what": which,
                             "refused": str(error)})  # fmt: skip
                break
            kind = operations.CATALOGUE[op]["basis"]
            basis = Basis(kind=kind, residual_mm=piece.facts["residual_mm"], **given)
            mesh = TriangleMesh(points, triangles)
            judged(mesh, basis, which, kind)
            if which == 1 and whole:
                for what, wrong in spoiled(mesh, measured, 7 * about["v"] + about["case"]).items():
                    judged(wrong, basis, what, kind)
                if op == "infer_reference":
                    most = 0.9 * INFERRED_BY["drawn"]["volume_share_pct"] / 100 * infer_volume(measured)
                    drawn = as_drawn(piece, mesh, most)
                    if drawn is None:
                        continue
                    judged(drawn, Basis(kind="drawn"), 1, "drawn")
                    for what, wrong in spoiled(drawn, measured, about["v"]).items():
                        judged(wrong, Basis(kind="drawn"), what, "drawn")
    return rows


def report(rows):
    """Tables, for all rows of one kind of run."""
    made = [r for r in rows if "decision" in r]
    for kind in ("cut", *SEGMENTED):
        mine = [r for r in made if r["kind"].startswith(kind)]
        if not mine:
            continue
        print(f"\n## {kind}\n\n| Basis | Offered | Shown | right, offered | right, shown | off mean/p95 mm, shown | of the cut process |\n|---|---|---|---|---|---|---|")
        for basis in (*INFERRED_BY, "all"):
            of = [r for r in mine if isinstance(r["what"], int) and basis in (r["basis"], "all")]
            ok = [r for r in of if r["decision"] == "inferred"]
            mid = lambda rs, n: f"{np.median([r[n] for r in rs if r[n] is not None]):.2f}" if any(r[n] is not None for r in rs) else "–"
            print(f"| {basis} | {len(of)} | {len(ok)} | {mid(of, 'right')} | {mid(ok, 'right')} | {mid(ok, 'off_mm')} / {mid(ok, 'off_p95_mm')} | {mid(ok, 'of_the_cut')} |")
        print("\n| Offered as they are | n | shown |\n|---|---|---|")
        for lo, hi, word in ((0.5, 1.01, "more than half right"), (0.25, 0.5, "a quarter to a half"), (0, 0.25, "less than a quarter")):
            of = [r for r in mine if isinstance(r["what"], int) and lo <= r["right"] < hi]
            print(f"| {word} | {len(of)} | {sum(r['decision'] == 'inferred' for r in of)} |")
        print("\n| Made wrong | n | of them under a quarter right | refused | of those under a quarter |\n|---|---|---|---|---|")
        for basis in (*INFERRED_BY, "all"):
            for what in ("moved_6", "moved_10", "larger", "mirrored", "lump"):
                of = [r for r in mine if str(r["what"]).startswith(what) and basis in (r["basis"], "all")]
                bad = [r for r in of if r["right"] < 0.25]
                no = lambda rs: sum(r["decision"] == "rejected" for r in rs)
                print(f"| {basis}, {what} | {len(of)} | {len(bad)} | {no(of)} | {no(bad)} |")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--cases", type=int, nargs="+", default=[])
    parser.add_argument("--kinds", nargs="+", default=["cut0", "cut1", "cut2", "model"])
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--offers", action="store_true", help="nothing spoiled; up to six pieces of "
                        "every basis, and pieces that two or three kinds of bases share")
    args = parser.parse_args()
    if args.cases and references.shape_for("vertebrae_L3") is None:
        parser.error(f"{references.FOLDER} must name the folder with the reference shape")
    tasks = [(str(args.folder), c, k, not args.offers) for c in args.cases for k in args.kinds]
    with Pool(args.jobs) as pool:
        for rows in pool.imap_unordered(one_run, tasks):
            with args.out.open("a", encoding="utf-8") as f:
                f.writelines(json.dumps(r) + "\n" for r in rows)
            print(rows[0]["case"], rows[0]["kind"], len(rows), flush=True)
    report([json.loads(line) for line in args.out.read_text().splitlines()])


if __name__ == "__main__":
    main()
