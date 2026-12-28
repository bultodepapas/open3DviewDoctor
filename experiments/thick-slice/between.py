"""What lies between the slices, judged by a series that had no part in it. No truth needed.

    python between.py <work folder> <study folder> [<study folder> ...]

The chosen (sagittal) series is segmented with the spine model and refined, and the surfaces are made
three times: ``fill`` from its slices alone, ``own`` with how the spine model's 1 mm map departs from
that between the slices, ``as_is`` with that map taken as it is there. The images of a series in another plane are read at the surface, only away from the sagittal
slices: ``on_edge`` is the share of the surface that lies on an edge there
(``trasluz.verify.image_edges``). No label of that other series is used.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from trasluz.core.volume import load_nifti
from trasluz.fuse.companions import choose_companions
from trasluz.fuse.register import register
from trasluz.fuse.stage import read_stack
from trasluz.fuse.view import side_view
from trasluz.ingest import ingest_study
from trasluz.mesh import DisplayParameters, build_meshes
from trasluz.prepare import filled_grid, interpolate_labels, left_as_drawn, needs_filling, slice_axis_of
from trasluz.prepare.refine import can_refine, refine_labels
from trasluz.segment import segment
from trasluz.segment.totalseg import SPINE_FILE
from trasluz.triage import triage
from trasluz.verify.image_edges import blur, edge_agreement, surface_points
from trasluz.verify.roundtrip import check_roundtrips

#: From the middle of a slice of the chosen series, in intervals: farther than this is "between".
BETWEEN = 0.25


def study_rows(source: Path, work: Path) -> list[dict]:
    study = ingest_study(source, work / "ingest")
    choice = triage(study)
    if choice.primary is None:
        print(source.name, "no series chosen")
        return []
    path = work / "ingest" / study.stack(choice.primary)[1].volume_file
    image = read_stack(study, choice.primary, work / "ingest")
    if not (work / "segment/provenance.json").exists():
        segment(path, work / "segment", "total_mr")
    if not (work / "segment" / SPINE_FILE).exists():
        print(source.name, "the spine model was not used")
        return []
    from trasluz.core.structures import StructureTable

    table = StructureTable.load(work / "segment/structures.json")
    given = load_nifti(work / "segment/labels.nii.gz")
    model_mm = json.loads((work / "segment/provenance.json").read_text())["model_resolution_mm"]
    if not needs_filling(given, 1.25):
        print(source.name, "thin slices")
        return []
    if not can_refine(image, model_mm):
        print(source.name, "pixels are not finer than the model's grid, so nothing is refined or filled this way")
        return []
    done = refine_labels(image, given, model_mm, keep=left_as_drawn(table))
    fine = load_nifti(work / "segment" / SPINE_FILE)
    fine = fine.with_data(np.where(fine.data > 0, fine.data.astype(np.int32) + 100, 0).astype(np.uint8))
    own = side_view(fine, None, np.eye(4), filled_grid(done.labels, 1.0))
    meshes, passed = {}, {}
    every = [int(v) for v in np.unique(done.labels.data) if v > 100]
    for name, shaped, as_is in (("fill", [], []), ("own", every, []), ("as_is", every, every)):
        full = interpolate_labels(done.labels, target_spacing_mm=1.0, outline=done.outline, model_view=own,
                                  model_view_for=shaped, model_view_as_is_for=as_is)
        made = build_meshes(done.labels, table, DisplayParameters(), filled=full.volume, outline=full.outline)
        meshes[name] = {k: m for k, m in made.meshes.items() if m.structure.label > 100}
        gate = check_roundtrips(
            {k: (m.display, m.structure.label) for k, m in meshes[name].items()}, done.labels
        )
        passed[name] = {k: g.passed for k, g in gate.items()}

    axis, rows = slice_axis_of(image), []
    for other in choose_companions(study, choice, choice.primary):
        second = read_stack(study, other, work / "ingest")
        found = register(image, second, given.data > 0)
        print(source.name, other, found.reason, round(found.disagreement_mm, 2), flush=True)
        if not found.accepted:
            continue
        picture, to = blur(second), found.matrix
        for key in meshes["fill"]:
            row = {"study": source.name, "series": other, "structure": key}
            for name in meshes:
                points, normals = surface_points(meshes[name][key].display)
                at = image.patient_to_index(points)[:, axis]
                there = np.abs(at - np.rint(at)) > BETWEEN
                points, normals = points[there], normals[there]
                got = edge_agreement(
                    picture, points @ to[:3, :3].T + to[:3, 3], normals @ to[:3, :3].T, blurred=True
                )
                if got is None:
                    break
                row[name] = {"on_edge": got.on_edge, "displaced": got.displaced, "points": got.points,
                             "gate5": bool(passed[name][key])}
            else:
                rows.append(row)
    return rows


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("work", type=Path)
    p.add_argument("studies", type=Path, nargs="+")
    a = p.parse_args()
    a.work.mkdir(parents=True, exist_ok=True)
    for source in a.studies:
        rows = study_rows(source, a.work / source.name)
        with (a.work / "between.jsonl").open("a") as out:
            out.writelines(json.dumps(r) + "\n" for r in rows)
        for part in ("vertebrae", "disc", "canal", "cord"):
            q = [r for r in rows if part in r["structure"]]
            if q:
                for w in ("fill", "own", "as_is"):
                    better = sum(r[w]["on_edge"] > r["fill"]["on_edge"] for r in q)
                    print(f"{source.name:18s} {part:10s} {w:6s} {len(q):3d}"
                          f"  on edge {np.mean([r[w]['on_edge'] for r in q]):.3f} (better than fill {better})"
                          f"  displaced {np.mean([r[w]['displaced'] for r in q]):.3f}"
                          f"  gate 5 refused {sum(not r[w]['gate5'] for r in q)}", flush=True)


if __name__ == "__main__":
    main()
