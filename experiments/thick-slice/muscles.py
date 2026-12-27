"""Which way should a long muscle be sliced? Perfect outlines, so only the direction of the slices counts.

    python muscles.py <Totalsegmentator_dataset_small_v201.zip> <work folder> --cases 10

Masks of the iliopsoas and the back muscles from thin CT (1.5 mm) are cut into slices 4.5 mm apart,
sagittal and axial, and go through filling and surface as in a run. ``ax-moved``: the axial slices put
back with a registration that is wrong by 1 mm.
"""

from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

import numpy as np

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume, load_nifti
from trasluz.fuse.source import length_of
from trasluz.mesh import DisplayParameters, TriangleMesh, build_meshes, signed_volume_mm3
from trasluz.mesh.distance import distance_to_surface, surface_samples
from trasluz.prepare import interpolate_labels
from trasluz.verify.roundtrip import check_roundtrips, mask_surface

KEYS = ("iliopsoas_left", "iliopsoas_right", "autochthon_left", "autochthon_right")
EVERY = 3
MIN_ML = 40.0


def table() -> StructureTable:
    return StructureTable(structures=[
        Structure(label=n, key=k, clinical_name=k, name_en=k, name_es=k, model="mask") for n, k in enumerate(KEYS, 1)
    ])


def read(archive: zipfile.ZipFile, case: str, work: Path) -> Volume | None:
    names, out = set(archive.namelist()), None
    for n, key in enumerate(KEYS, 1):
        name = next((q for q in names if q.endswith(f"{case}/segmentations/{key}.nii.gz")), None)
        if name is None:
            return None
        path = work / case / f"{key}.nii.gz"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_bytes(archive.read(name))
        mask = load_nifti(path)
        if out is None:
            out = mask.with_data(np.zeros(mask.shape, np.uint8))
        out.data[mask.data > 0] = n
    return out


def cut(truth: Volume, direction: np.ndarray) -> tuple[Volume, Volume]:
    """Every third slice along the axis nearest to ``direction``, and the truth where those reach."""
    axis = int(np.argmax(np.abs(truth.direction.T @ direction)))
    n = truth.shape[axis] // EVERY * EVERY
    pick, whole = [slice(None)] * 3, [slice(None)] * 3
    pick[axis], whole[axis] = slice(1, n, EVERY), slice(0, n)
    affine = truth.affine.copy()
    affine[:3, 3] = truth.index_to_patient(np.eye(3)[axis])
    affine[:3, axis] *= EVERY
    return Volume(np.ascontiguousarray(truth.data[tuple(pick)]), affine), Volume(
        np.ascontiguousarray(truth.data[tuple(whole)]), truth.affine)


def far(mesh: TriangleMesh, goal: TriangleMesh) -> tuple[float, float]:
    found = []
    for a, b in ((mesh, goal), (goal, mesh)):
        points, area = surface_samples(a, 2.0)
        at = np.random.default_rng(0).choice(len(points), 20000, p=area / area.sum())
        found.append(distance_to_surface(points[at], b))
    return float(np.mean([d.mean() for d in found])), float(max(np.percentile(d, 95) for d in found))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("archive", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--cases", type=int, default=10)
    a = p.parse_args()
    rows, done = [], 0
    with zipfile.ZipFile(a.archive) as archive:
        cases = sorted({q.split("/segmentations/")[0].rsplit("/", 1)[-1] for q in archive.namelist() if "/segmentations/" in q})
        for case in cases:
            if done == a.cases:
                break
            truth = read(archive, case, a.work)
            if truth is None or min(np.sum(truth.data == n) for n in range(1, 5)) * truth.voxel_volume_mm3 < MIN_ML * 1e3:
                continue
            done += 1
            for way, direction in (("sag", [1, 0, 0]), ("ax", [0, 0, 1])):
                thick, _ = cut(truth, np.array(direction, float))
                full = interpolate_labels(thick, target_spacing_mm=1.5, subvoxel=True)
                built = build_meshes(thick, table(), DisplayParameters(), filled=full.volume, outline=full.outline).meshes
                gate = check_roundtrips({k: (m.display, m.structure.label) for k, m in built.items()}, thick)
                for n, key in enumerate(KEYS, 1):
                    goal = mask_surface(truth.with_data(truth.data == n))
                    size = (truth.data == n).sum() * truth.voxel_volume_mm3
                    versions = [(way, built[key].display)]
                    if way == "ax":
                        shift = np.ones(3) / np.sqrt(3)
                        versions.append(("ax-moved", TriangleMesh(versions[0][1].points + shift, versions[0][1].triangles)))
                    for name, mesh in versions:
                        mean, p95 = far(mesh, goal)
                        rows.append({"case": case, "key": key, "way": name, "mean": mean, "p95": p95,
                                     "volume_pct": 100 * (signed_volume_mm3(mesh) / size - 1),
                                     "gate5": gate[key].passed, "elongation": length_of(truth, n)[1],
                                     "from_body_axis_deg": float(np.degrees(np.arccos(abs(length_of(truth, n)[0][2]))))})
            print(case, flush=True)
    (a.work / "muscles.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(f"{'muscle':12s} {'way':9s}  n   mean    p95  volume%  gate5  elongation  tilt")
    for part in ("iliopsoas", "autochthon"):
        for way in ("sag", "ax", "ax-moved"):
            q = [r for r in rows if r["key"].startswith(part) and r["way"] == way]
            v = [np.mean([r[c] for r in q]) for c in ("mean", "p95", "volume_pct", "gate5", "elongation", "from_body_axis_deg")]
            print(f"{part:12s} {way:9s} {len(q):3d} {v[0]:6.3f} {v[1]:6.3f} {v[2]:7.2f} {v[3]:6.2f} {v[4]:8.2f} {v[5]:8.1f}")
        pairs = {(r["case"], r["key"], r["way"]): r["mean"] for r in rows if r["key"].startswith(part)}
        keys = {k[:2] for k in pairs}
        print(part, "axial better in", sum(pairs[*k, "ax"] < pairs[*k, "sag"] for k in keys), "of", len(keys),
              "; moved by 1 mm:", sum(pairs[*k, "ax-moved"] < pairs[*k, "sag"] for k in keys))


if __name__ == "__main__":
    main()
