"""The surface a person sees, before and after, against the thin truth. In 3D.

    python surfaces.py <folder of series.py or fine_truth.py> --cases knee --series sag [--degraded 0.5]
    python surfaces.py <folder of series.py> --cases 5 --series sag --spine [--ways old refined ...]

``--spine``: from the pipeline's labels (``<case>/<series>/spine``), one row per vertebra and disc of the
spine model. ``own-grid`` is that model's own 1 mm map, drawn as it is.

Starts from the model's outlines (--model, soft-<task>.npz) or, with --degraded, from the truth as a model
on a 1.5 mm grid would give it back. Ways: ``old`` (the pipeline until now), ``smooth-field`` (no
image, the surface drawn between voxel centres), ``refined`` (outlines moved to the image's edges).
"""

from __future__ import annotations

import argparse
import json
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from outlines import PARTS, SAME_PART, degraded, spine_labels, truth_of

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume, load_nifti
from trasluz.fuse.register import register
from trasluz.fuse.view import side_view
from trasluz.mesh import DisplayParameters, TriangleMesh, build_meshes, signed_volume_mm3
from trasluz.mesh.distance import distance_to_surface, surface_samples
from trasluz.prepare import filled_grid, interpolate_labels, needs_filling
from trasluz.prepare.refine import RefineParameters, refine_labels
from trasluz.verify.roundtrip import check_roundtrips, mask_surface

MODEL_MM = 1.5


def table(values) -> StructureTable:
    return StructureTable(
        structures=[
            Structure(label=v, key=f"s{v}", clinical_name=f"s{v}", name_en=f"s{v}", name_es=f"s{v}", model="x")
            for v in map(int, values)
        ]
    )


def way(name: str, image: Volume, labels: Volume, companions=(), kept=None, series="", model_map=None):
    """Label map on the scan's grid, meshes and gate 5 for one way of doing it."""
    names, _, rest = name.partition(":")
    settings = {k: float(v) for k, v in (q.split("=") for q in rest.split(",") if q)}
    planes = names.split("+")[1:]  # "refined+cor+ax"
    names = names.split("+")[0]
    exact = settings.pop("exact", 0)  # take the known movement instead of registering
    iterations = int(settings.pop("iterations", DisplayParameters().outline_iterations))
    show = table(v for v in np.unique(labels.data) if v)
    outline, model_mm = None, MODEL_MM
    if names != "old":
        weights = RefineParameters(**({"gain": 0.0} if names == "smooth-field" else {}) | settings)
        done = refine_labels(image, labels, MODEL_MM, weights, (kept or {}).get(series, ()))
        labels, outline, model_mm = done.labels, done.outline, None
    filled = None
    if needs_filling(labels, 1.25):
        others = []
        for plane, second, second_labels, motion in companions:
            if plane not in planes:
                continue
            matrix = np.linalg.inv(motion) if exact else None
            if matrix is None:
                found = register(image, second, labels.data > 0)
                if not found.accepted:
                    print("not registered", plane, found.reason, found.disagreement_mm)
                    continue
                matrix = found.matrix
            if names == "old":
                own, near = second_labels, None
            else:
                fine = refine_labels(second, second_labels, MODEL_MM, weights, (kept or {}).get(plane, ()))
                own, near = fine.labels, fine.outline
            others.append(side_view(own, near, matrix, filled_grid(labels, 1.0)))
        if "own" in planes:  # the model's own reading between the slices of this series
            others.append(side_view(model_map, None, np.eye(4), filled_grid(labels, 1.0)))
        got = interpolate_labels(labels, target_spacing_mm=1.0, outline=outline, others=others)
        if others:
            helped = [f.other_series for f in got.record.structures]
            print(name, "other series used for", sum(helped), "of", len(helped), flush=True)
        filled, outline = got.volume, got.outline
    display = DisplayParameters(model_resolution_mm=model_mm, outline_iterations=iterations)
    meshes = build_meshes(labels, show, display, filled=filled, outline=outline).meshes
    gate = check_roundtrips(
        {k: (m.display, m.structure.label) for k, m in meshes.items()}, labels, model_resolution_mm=model_mm
    )
    for key, result in gate.items():
        for g in result.gates:
            if g.stops_pipeline:
                print(name, key, g.check, {k: v for k, v in g.values.items() if "vox" in k or "pct" in k}, flush=True)
    return labels, meshes, gate


def pick(mesh, n: int, side: float):
    points, area = surface_samples(mesh, side)
    return points[np.random.default_rng(0).choice(len(points), n, p=area / area.sum())]


def compare(mesh, truth_mesh, truth_volume: float, n: int = 8000) -> dict:
    a, b = pick(mesh, n, 2.0), pick(truth_mesh, n, 2.0)
    d, e = distance_to_surface(a, truth_mesh), distance_to_surface(b, mesh)
    return {
        "mean": float((d.mean() + e.mean()) / 2),
        "p95": float(max(np.percentile(d, 95), np.percentile(e, 95))),
        "max": float(max(d.max(), e.max())),
        "volume_pct": float(100 * (signed_volume_mm3(mesh) / truth_volume - 1)),
    }


def model_labels(folder: Path, image: Volume) -> Volume:
    """What the real model drew: vertebrae (its own numbers) and all discs together as 100."""
    out = np.zeros(image.shape, np.uint8)
    discs = np.load(folder / "soft-total_mr.npz")["labels_native"] == 20
    bones = np.load(folder / "soft-vertebrae_mr.npz")["labels_native"]
    out[discs] = 100
    out[bones > 0] = bones[bones > 0]
    return image.with_data(out)


def joined(meshes) -> TriangleMesh:
    """Several surfaces as one, for a distance."""
    start = np.cumsum([0] + [len(m.points) for m in meshes])[:-1]
    return TriangleMesh(
        np.concatenate([m.points for m in meshes]),
        np.concatenate([m.triangles + n for m, n in zip(meshes, start)]),
    )


def compare_same_part(mesh, truth_mesh, first, n: int = 20000) -> dict:
    """As ``compare``, but only where the model (its surface ``first``) and the people who drew
    the truth mean the same part: they do not outline the same processes."""
    a, b = pick(mesh, n, 2.0), pick(truth_mesh, n, 2.0)
    d = distance_to_surface(a, truth_mesh)
    e = distance_to_surface(b, mesh)[distance_to_surface(b, first) <= SAME_PART]
    d = d[(distance_to_surface(a, first) <= SAME_PART) & (d <= 2 * SAME_PART)]
    return {
        "mean": float((d.mean() + e.mean()) / 2),
        "p95": float(max(np.percentile(d, 95), np.percentile(e, 95))),
        "max": float(max(d.max(), e.max())),
        "volume_pct": float("nan"),
    }


def spine_job(task) -> list[dict]:
    """Every vertebra and disc by itself. The truth's label is the one it overlaps most, because the
    masks count levels from below and the model names them."""
    root, case, series, ways = task

    def read(name):
        image = load_nifti(root / str(case) / name / "image.nii.gz")
        labels, parts = spine_labels(root / str(case) / name / "spine")
        return image.with_data(image.data.astype(np.float32)), labels, parts

    image, start, parts = read(series)
    truth = inside_box(truth_of(root, case, series), image)
    motions = json.loads((root / str(case) / "motion.json").read_text())
    own = np.array(motions.get(series, np.eye(4)))
    companions, kept = [], {series: {v for v, p in parts.items() if p != "bones"}}
    for name in ("cor", "ax"):
        if (root / str(case) / name / "spine/structures.json").exists():
            second, labels, other = read(name)
            companions.append((name, second, labels, np.linalg.inv(own) @ np.array(motions[name])))
            kept[name] = {v for v, p in other.items() if p != "bones"}
    names = {s["label"]: s["key"] for s in json.loads(
        (root / str(case) / series / "spine/structures.json").read_text())["structures"]}
    at = np.argwhere(truth.data > 0)
    index = np.rint(image.patient_to_index(truth.index_to_patient(at))).astype(int)
    ok = np.all((index >= 0) & (index < image.shape), axis=1)
    mine, theirs = start.data[tuple(index[ok].T)], truth.data[tuple(at[ok].T)]
    goal = {}
    for v, part in parts.items():
        wanted = (theirs < 100) if part == "bones" else (theirs > 200)
        count = np.bincount(theirs[(mine == v) & wanted])
        if part == "canal" or names[v] == "sacrum" or not len(count) or count.max() < 500:
            continue
        goal[v] = mask_surface(truth.with_data(truth.data == int(count.argmax())))
    rows, first = [], {}
    for name in ["old"] + [w for w in ways if w != "old"]:
        clock = time.perf_counter()
        fine = load_nifti(root / str(case) / series / "spine/spine-1mm.nii.gz")
        fine = fine.with_data(np.where(fine.data > 0, fine.data.astype(np.int32) + 100, 0).astype(np.uint8))
        if name == "own-grid":
            here = [int(v) for v in np.unique(fine.data) if v]
            meshes, gate = build_meshes(fine, table(here), DisplayParameters()).meshes, {}
        else:
            _, meshes, gate = way(name, image, start, companions, kept, series, fine)
        seconds = time.perf_counter() - clock
        for v, surface in goal.items():
            key = f"s{v}"
            if key not in meshes:
                continue
            mesh = meshes[key].display
            first.setdefault(v, mesh)
            rows.append(
                {"case": str(case), "series": series, "way": name, "group": parts[v], "level": names[v]}
                | {"seconds": seconds}
                | compare_same_part(mesh, surface, first[v])
                | {"gate5": float(gate[key].passed) if key in gate else float("nan")}
            )
    return rows


def model_job(task) -> list[dict]:
    root, case, series, ways = task
    here = root / str(case) / series

    def read(name):
        image = load_nifti(root / str(case) / name / "image.nii.gz")
        image = image.with_data(image.data.astype(np.float32))
        return image, model_labels(root / str(case) / name, image)

    if not (here / "soft-vertebrae_mr.npz").exists():
        return []
    image, start = read(series)
    truth = inside_box(truth_of(root, case, series), image)
    motions = json.loads((root / str(case) / "motion.json").read_text())
    own = np.array(motions.get(series, np.eye(4)))
    companions = []
    for name in ("cor", "ax", "sag"):
        if name != series and (root / str(case) / name / "soft-vertebrae_mr.npz").exists():
            companions.append((name, *read(name), np.linalg.inv(own) @ np.array(motions[name])))
    goal = {
        "vertebrae": mask_surface(truth.with_data((truth.data > 0) & (truth.data < 100))),
        "discs": mask_surface(truth.with_data(truth.data > 200)),
    }
    rows, first = [], {}
    for name in ["old"] + [w for w in ways if w != "old"]:
        clock = time.perf_counter()
        _, meshes, gate = way(name, image, start, companions)
        seconds = time.perf_counter() - clock
        for group, wanted in (("vertebrae", lambda v: v < 100), ("discs", lambda v: v == 100)):
            mine = [k for k in meshes if wanted(int(k[1:]))]
            if not mine or not len(goal[group].points):
                continue
            surface = joined([meshes[k].display for k in mine])
            first.setdefault(group, surface)
            rows.append(
                {"case": str(case), "series": series, "way": name, "group": group, "seconds": seconds}
                | compare_same_part(surface, goal[group], first[group])
                | {"gate5": float(np.mean([gate[k].passed for k in mine]))}
            )
    return rows


def inside_box(truth: Volume, image: Volume) -> Volume:
    """The truth where the thick series has data: its ends are not the series' fault."""
    ijk = np.stack(np.meshgrid(*[(0, n - 1) for n in truth.shape], indexing="ij"), -1).reshape(-1, 3)
    if np.all(np.abs(image.patient_to_index(truth.index_to_patient(ijk))) < 1e9):
        out = truth.data.copy()
        grid = np.stack(np.meshgrid(*map(np.arange, truth.shape), indexing="ij"), -1)
        for i in range(truth.shape[0]):
            q = image.patient_to_index(truth.index_to_patient(grid[i]))
            out[i][np.any((q < -0.5) | (q > np.array(image.shape) - 0.5), axis=-1)] = 0
    return truth.with_data(out)


def job(task) -> list[dict]:
    root, case, series, ways, wobble = task
    here = root / str(case) / series
    if not (here / "image.nii.gz").exists():
        return []
    image = load_nifti(here / "image.nii.gz")
    image = image.with_data(image.data.astype(np.float32))
    truth = inside_box(truth_of(root, case, series), image)
    start = degraded(image, truth, MODEL_MM, wobble, sum(map(ord, str(case))))
    rows, goal = [], {}
    group = {v: g for g, values in PARTS.items() for v in values}
    for v in np.unique(start.data):
        if v and (start.data == v).sum() * image.voxel_volume_mm3 > 500:
            at = np.argwhere(truth.data == v)
            lo, hi = at.min(0), at.max(0) + 1
            affine = truth.affine.copy()
            affine[:3, 3] = truth.index_to_patient(lo)
            part = Volume(truth.data[tuple(slice(a, b) for a, b in zip(lo, hi))] == v, affine)
            goal[int(v)] = mask_surface(part), part.data.sum() * part.voxel_volume_mm3
    companions = []
    for n, plane in enumerate(("cor", "ax"), start=1):
        if (root / str(case) / plane / "image.nii.gz").exists() and series not in ("iso", plane):
            second = load_nifti(root / str(case) / plane / "image.nii.gz")
            second = second.with_data(second.data.astype(np.float32))
            moved = truth_of(root, case, plane)
            wobbled = degraded(second, moved, MODEL_MM, wobble, sum(map(ord, str(case))) + n)
            motion = json.loads((root / str(case) / "motion.json").read_text())[plane]
            companions.append((plane, second, wobbled, np.array(motion)))
    for name in ways:
        clock = time.perf_counter()
        _, meshes, gate = way(name, image, start, companions)
        seconds = time.perf_counter() - clock
        for v, (surface, volume) in goal.items():
            m = meshes[f"s{v}"]
            rows.append(
                {"case": str(case), "series": series, "way": name, "label": v, "group": group[v], "seconds": seconds}
                | compare(m.display, surface, volume)
                | {"gate5": gate[f"s{v}"].passed}
            )
    return rows


COLUMNS = ("mean", "p95", "max", "volume_pct", "gate5", "seconds")


def show(rows: list[dict]) -> None:
    print(f"{'series':6s} {'group':9s} {'way':34s} cases " + "".join(f"{c:>9s}" for c in COLUMNS))
    keys = dict.fromkeys((r["series"], r["group"], r["way"]) for r in rows)
    for s, g, w in sorted(keys, key=lambda k: k[:2]):
        q = [r for r in rows if (r["series"], r["group"], r["way"]) == (s, g, w)]
        by = [[r for r in q if r["case"] == c] for c in dict.fromkeys(r["case"] for r in q)]
        v = [np.mean([np.mean([r[c] for r in b]) for b in by]) for c in COLUMNS]
        print(f"{s:6s} {g:9s} {w:34s} {len(by):4d}  " + "".join(f"{x:9.3f}" for x in v))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--cases", nargs="+", required=True)
    p.add_argument("--series", nargs="+", default=["sag"])
    p.add_argument("--ways", nargs="+", default=["old", "smooth-field", "refined"])
    p.add_argument("--degraded", type=float, default=0.0)
    p.add_argument("--model", action="store_true", help="start from the real model's outlines")
    p.add_argument("--spine", action="store_true", help="start from the pipeline's labels, spine model included")
    p.add_argument("--out", type=Path)
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    with Pool(a.workers) as pool:
        tasks = [(a.root, c, s, a.ways, a.degraded) for c in a.cases for s in a.series]
        if a.model or a.spine:
            do = spine_job if a.spine else model_job
            rows = [r for part in pool.imap(do, [t[:4] for t in tasks]) for r in part]
        else:
            rows = [r for part in pool.imap(job, tasks) for r in part]
    if a.out:
        a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    show(rows)


if __name__ == "__main__":
    main()
