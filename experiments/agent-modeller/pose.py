"""How well a radiograph can be laid over a model: radiographs with a known pose, and real ones.

Known pose: a radiograph is computed from a public CT with the body turned and shifted by random
amounts, with noise, a slow change of brightness as from scatter, and an unknown contrast curve. The
model is the surface of the bones' label maps. ``find_pose`` gets the radiograph and the model and
nothing else, and starts from the usual set-up.

    python pose.py simulated <TotalSegmentator zip> <out.jsonl> --cases 12 --workers 4
    python pose.py real <lidc-realpairs folder> <out.jsonl>
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
import zipfile
from multiprocessing import Pool
from pathlib import Path

import nibabel as nib
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "thick-slice"))
from compare import table

from trasluz.core.volume import Volume, load_nifti
from trasluz.mesh import DisplayParameters, build_meshes
from trasluz.simulate import project, radiograph, register
from trasluz.simulate.project import View

BONES = (
    *(f"vertebrae_{n}" for n in ("T10", "T11", "T12", "L1", "L2", "L3", "L4", "L5")),
    "sacrum", "hip_left", "hip_right",
)  # fmt: skip
PIXEL = 0.4


def load(archive: str, case: str) -> tuple[Volume, dict[str, Volume]]:
    out = {}
    with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory() as d:
        names = [n for n in z.namelist() if n.startswith(f"{case}/") and n.endswith(".nii.gz")]
        for name in names:
            stem = Path(name).name.removesuffix(".nii.gz")
            if stem == "ct" or stem in BONES:
                path = Path(d) / f"{stem}.nii.gz"
                path.write_bytes(z.read(name))
                out[stem] = load_nifti(path)
    return out.pop("ct"), out


def usable(archive: str, most: int) -> list[str]:
    """Subjects with all five lumbar vertebrae whole in the picture, in the order of the archive."""
    found = []
    with zipfile.ZipFile(archive) as z:
        cases = sorted({n.split("/")[0] for n in z.namelist() if n.endswith("ct.nii.gz")})
        for case in cases:
            whole = True
            for v in ("L1", "L2", "L3", "L4", "L5"):
                raw = z.read(f"{case}/segmentations/vertebrae_{v}.nii.gz")
                m = np.asarray(nib.Nifti1Image.from_bytes(__import__("gzip").decompress(raw)).dataobj)
                z_any = np.flatnonzero(m.any(axis=(0, 1)))
                whole &= bool(len(z_any)) and z_any[0] > 0 and z_any[-1] < m.shape[2] - 1
                if not whole:
                    break
            if whole:
                found.append(case)
            if len(found) == most:
                break
    return found


def surfaces(masks: dict[str, Volume]):
    first = next(iter(masks.values()))
    label = np.zeros(first.shape, np.uint8)
    for n, m in enumerate(masks.values(), 1):
        label[m.data > 0] = n
    present = [int(n) for n in np.unique(label) if n]
    made = build_meshes(
        Volume(label, first.affine), table(present), DisplayParameters(model_resolution_mm=1.5)
    )
    return [m.display for m in made.meshes.values()]


def simulated(job) -> dict:
    archive, case, view_name, seed = job
    rng = np.random.default_rng(seed)
    ct, masks = load(archive, case)
    meshes = surfaces(masks)
    spine = [m for m, (n, v) in zip(meshes, masks.items(), strict=False) if v.data.any()] or meshes
    points = np.concatenate([m.points for m in spine])
    about = (points.min(axis=0) + points.max(axis=0)) / 2
    true = register.Pose(rng.uniform(-10, 10, 3), rng.uniform(-25, 25, 3), about)
    low, high = ct.index_to_patient(np.array([[0, 0, 0], np.array(ct.shape) - 1]))
    tall = min(abs(high[2] - low[2]) - 20, 330.0)
    machine = project.standard_view(
        view_name, about, (tall * 1.25, 330.0), PIXEL,
        source_to_detector_mm=1150.0, centre_to_detector_mm=200.0,
    )  # fmt: skip
    seen = machine.moved(true.rotation, about, true.shift_mm)
    image = project.attenuation(ct, seen.coarser(2), step_mm=1.5)
    image = np.kron(image, np.ones((2, 2)))
    from scipy import ndimage

    through = np.exp(-ndimage.gaussian_filter(image, 1.0))
    scatter = ndimage.gaussian_filter(through, 60) * rng.uniform(0.2, 1.0)
    count = rng.poisson(3e4 * (through + scatter)) / 3e4
    dark = -np.log(np.maximum(count, 1e-6))
    dark = (dark - dark.min()) / np.ptp(dark)
    image = dark ** rng.uniform(0.6, 1.6) * 4000 + rng.normal(0, 8, dark.shape)
    x = radiograph.Radiograph(image.astype(np.float32), PIXEL, 1150.0, True, None)
    t = time.time()
    f = register.find_pose(x, meshes, view_name)
    a, share = seen.project(points)
    b, _ = f.view.project(points)
    err = np.linalg.norm(a - b, axis=1) * PIXEL * share
    return {
        "case": case, "view": view_name, "seed": seed, "accepted": f.accepted,
        "reasons": f.reasons, "likeness": f.likeness, "other_place": f.other_place,
        "spread_mm": f.spread_mm, "error_mm": float(err.mean()),
        "error_p95_mm": float(np.percentile(err, 95)), "seconds": time.time() - t,
        "true_turn": true.turn_deg.tolist(), "found_turn": f.pose.turn_deg.tolist(),
        "bones": len(meshes),
    }  # fmt: skip


SPINE = tuple(range(25, 51))  # the numbers of TotalSegmentator's "total" task, sacrum to C1
BONE_NUMBERS = (*SPINE, 71, 72, 73, 74, *range(92, 117))


def providers_view(folder: Path, volume: Volume, name: str, shape) -> View:
    """The machine as the dataset's authors placed it: RAS, zero at the middle of the volume."""
    g = json.loads((folder / f"{name}_pose.json").read_text())
    pose, ras = np.array(g["pose"]), np.diag([-1.0, -1.0, 1.0])
    source = ras @ pose[:3, 3] + volume.index_to_patient(np.array(volume.shape) / 2)
    x, y, z = (ras @ pose[:3, i] for i in range(3))
    pixel = g["delx"] * g["width"] / shape[1]
    corner = source + g["sdd"] * y
    corner = corner + pixel * ((shape[1] - 1) / 2 * x + (shape[0] - 1) / 2 * z)
    return View(source, corner, -x * pixel, -z * pixel, shape)


def real(job) -> dict:
    root, case, name, which = job
    volume = load_nifti(root / "segmentations" / case / "seg.nii.gz")
    kept = np.where(np.isin(volume.data, SPINE if which == "spine" else BONE_NUMBERS), volume.data, 0)
    volume = volume.with_data(kept.astype(np.uint8))
    made = build_meshes(
        volume, table([int(v) for v in np.unique(kept) if v]),
        DisplayParameters(model_resolution_mm=1.5),
    )  # fmt: skip
    meshes = [m.display for m in made.meshes.values()]
    points = np.concatenate([m.points[::20] for m in meshes])
    x, view_name = radiograph.upright(radiograph.read(root / "radiographs" / case / f"{name}.dcm"))
    theirs = providers_view(root / "geometry" / case, volume, name, x.image.shape)
    t = time.time()
    f = register.find_pose(x, meshes, view_name)
    a, share = theirs.project(points)
    b, _ = f.view.project(points)
    err = np.linalg.norm(a - b, axis=1) * x.pixel_mm * share
    return {
        "case": case, "film": name, "bones": which, "accepted": f.accepted, "reasons": f.reasons,
        "likeness": f.likeness, "other_place": f.other_place, "spread_mm": f.spread_mm,
        "from_providers_pose_mm": float(err.mean()), "seconds": time.time() - t,
    }  # fmt: skip


def run(work, jobs, workers: int, path: str) -> None:
    with Pool(workers) as pool, open(path, "a") as out:
        for r in pool.imap_unordered(work, jobs):
            out.write(json.dumps(r) + "\n")
            out.flush()
            print({k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items()}, flush=True)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=["simulated", "real", "list"])
    p.add_argument("source")
    p.add_argument("out")
    p.add_argument("--cases", type=int, default=12)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--skip", type=int, default=0)
    a = p.parse_args()
    if a.what == "real":
        root = Path(a.source)
        found = sorted(p.name for p in (root / "radiographs").iterdir() if p.is_dir())
        jobs = [(root, c, n, w) for c in found for n in ("pa", "ll") for w in ("spine", "all")]
        run(real, jobs, a.workers, a.out)
        return
    cases = usable(a.source, a.cases + a.skip)[a.skip :]
    print(cases, flush=True)
    if a.what == "list":
        return
    jobs = [(a.source, c, v, 100 * n + k) for n, c in enumerate(cases, a.skip)
            for k, v in enumerate(("front", "right_side"))]  # fmt: skip
    run(simulated, jobs, a.workers, a.out)


if __name__ == "__main__":
    main()
