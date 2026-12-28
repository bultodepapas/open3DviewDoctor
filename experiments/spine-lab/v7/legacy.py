"""Compare a uniquely matched coarse application run with the frozen review geometry.

Only display meshes in the original LPS frame are exported. Distances quantify
disagreement over the full surfaces, including regions outside common coverage.
"""

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from trasluz.core.hashing import sha256_file, sidecar_path, verify_sidecar, write_sidecar
from trasluz.core.volume import load_nifti
from trasluz.ingest.records import StudyRecord
from trasluz.mesh import MeshManifest, TriangleMesh, read_vtp

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB / "v6"), str(LAB)]
from distances import MAX_SIDE, compare
from surface import read

PARTS = {
    "vertebrae": "vertebrae_",
    "intervertebral_discs": "intervertebral_disc_",
    "spinal_cord": "spinal_cord",
    "sacrum": "sacrum",
}


def source_hashes(base, review):
    verify_sidecar(review / "support.json")
    support = json.loads((review / "support.json").read_text())
    if support["model_sha256"] != verify_sidecar(review / "v5.npz"):
        raise ValueError("Review model mismatch")
    stacks = {}
    for key, folder in (("base", base), ("axial_fit", base.parent / "axial-fit")):
        registry = folder / "registration.json"
        if sha256_file(registry) != support["registration_sha256"][key]:
            raise ValueError("Unmatched registration")
        for name, digest in json.loads(registry.read_text())["inputs"].items():
            if name in {"native.nii.gz", "other.nii.gz"}:
                continue
            if Path(name).name != name or not name.endswith(".nii.gz"):
                raise ValueError("Unexpected registry entry")
            if sha256_file(folder / name) != digest or stacks.setdefault(name, digest) != digest:
                raise ValueError("Inconsistent source volumes")
    if not {"source.nii.gz", "cross.nii.gz"}.issubset(stacks):
        raise ValueError("Missing source or companion")
    return Counter(stacks.values())


def match(root, expected):
    runs = []
    for path in sorted(root.rglob("mesh/meshes.json")):
        run = path.parents[1]
        study = run / "ingest/study.json"
        if not study.is_file() or not (run / "model.glb").is_file():
            continue
        verify_sidecar(study)
        volumes = [s for _, s in StudyRecord.load(study).stacks() if s.volume_file]
        if Counter(s.volume_sha256 for s in volumes) != expected:
            continue
        for stack in volumes:
            src = (study.parent / stack.volume_file).resolve()
            if (
                not src.is_relative_to(study.parent.resolve())
                or sha256_file(src) != stack.volume_sha256
            ):
                raise ValueError("Invalid matched image")
        runs.append(run)
    if len(runs) != 1:
        raise ValueError("Require exactly one application run with all source volumes matched")
    return runs[0]


def verified_mesh(run, entry, labels, bound):
    """Test the unsmoothed surface against its mask before using its display counterpart."""
    meshes = []
    for kind in ("reference", "display"):
        filename = getattr(entry, kind + "_file")
        if filename != f"{kind}/{entry.structure.key}.vtp":
            raise ValueError("Unexpected mesh filename")
        path = run / "mesh" / filename
        if not path.resolve().is_relative_to(run.resolve()) or sha256_file(path) != getattr(
            entry, kind + "_sha256"
        ):
            raise ValueError("Mesh checksum mismatch")
        meshes.append(read_vtp(path))
    raw, display = meshes
    data = labels.data == entry.structure.label
    bounds = []
    for axis in range(3):
        active = np.flatnonzero(data.any(axis=tuple(i for i in range(3) if i != axis)))
        if not len(active):
            raise ValueError("Missing label")
        bounds.append([active[0] - 0.5, active[-1] + 0.5])
    grid = labels.patient_to_index(raw.points)
    if not np.allclose([grid.min(0), grid.max(0)], np.array(bounds).T, rtol=0, atol=1e-4):
        raise ValueError("Reference and source label bounds disagree")
    if raw.points.shape != display.points.shape or not np.array_equal(
        raw.triangles, display.triangles
    ):
        raise ValueError("Display correspondence changed")
    motion = float(np.linalg.norm(raw.points - display.points, axis=1).max())
    if motion > bound + 1e-6 or abs(motion - entry.display_displacement_max_mm) > 1e-6:
        raise ValueError("Display displacement mismatch")
    return display


def pool(meshes):
    """Concatenate components without welding boundaries or changing coordinates."""
    vertices, faces = [], []
    offset = 0
    for mesh in meshes:
        vertices.append(mesh.points)
        faces.append(mesh.triangles + offset)
        offset += len(mesh.points)
    return TriangleMesh(np.vstack(vertices), np.vstack(faces))


def run(root, base, review, out):
    if not out.resolve().is_relative_to(Path("data/spine-lab").resolve()):
        raise ValueError("Keep derived surfaces in the private lab")
    archive, report = out / "legacy.npz", out / "legacy.json"
    if any(f.exists() or f.is_symlink() for p in (archive, report) for f in (p, sidecar_path(p))):
        raise ValueError("Use a fresh output")
    expected = source_hashes(base, review)
    source = match(root, expected)
    manifest = MeshManifest.model_validate_json((source / "mesh/meshes.json").read_text())
    label_path = source / "segment/labels.nii.gz"
    if manifest.frame != "LPS mm" or manifest.labels_sha256 != verify_sidecar(label_path):
        raise ValueError("Expected native LPS meshes with a verified source mask")
    labels = load_nifti(label_path)
    if not labels.same_grid(load_nifti(base / "source.nii.gz")):
        raise ValueError("Source and labels differ in physical space")
    model = read(review / "v5.npz")
    arrays, parts = {}, {}
    for key, prefix in PARTS.items():
        entries = [e for e in manifest.meshes if e.structure.key == key]
        if not entries and key == "sacrum":
            continue
        if len(entries) != 1:
            raise ValueError("Missing or ambiguous coarse structure")
        entry = entries[0]
        old = verified_mesh(source, entry, labels, manifest.display_bound_mm)
        names = sorted(
            k for k in model if k.startswith(prefix) if prefix.endswith("_") or k == prefix
        )
        if not names:
            raise ValueError("No counterpart for coarse surface")
        new = pool([model[k] for k in names])
        lo, hi = old.points.min(0), old.points.max(0)
        if np.any(lo >= new.points.max(0)) or np.any(hi <= new.points.min(0)):
            raise ValueError("Disjoint model extents")
        metrics, _ = compare(old, new, partial=True)
        parts[key] = {
            "v5_parts": names,
            "touches_scan_edge": entry.touches_scan_edge,
            "coarse_extent_mm": (hi - lo).tolist(),
            "v5_extent_mm": np.ptp(new.points, axis=0).tolist(),
            **metrics,
        }
        arrays[key + "__v"], arrays[key + "__f"] = old.points, old.triangles
        print(key, "compared", flush=True)
    out.mkdir(parents=True, mode=0o700, exist_ok=True)
    with archive.open("xb") as stream:
        np.savez_compressed(stream, **arrays)
    result = {
        "frame": "LPS mm",
        "matched_volumes": expected.total(),
        "archive_sha256": write_sidecar(archive),
        "v5_sha256": verify_sidecar(review / "v5.npz"),
        "step_mm": MAX_SIDE,
        "old": "Application display meshes",
        "new": "V5 meshes pooled by coarse class without welding or clipping",
        "scope": (
            "Bidirectional sampled nearest-triangle distances over whole surfaces, with area "
            "weights for means, percentiles and tolerance coverage. Extents follow LPS axes. "
            "The methods differ in covered length, end caps, smoothing and segmentation. "
            "Pooling removes level identity. A nearby surface can belong to another level. "
            "Both models use the same images. Neither supplies independent reference anatomy, "
            "so these differences cannot establish which is more accurate."
        ),
        "v5_unmatched": sorted(set(model) - {n for p in parts.values() for n in p["v5_parts"]}),
        "parts": parts,
    }
    with report.open("x") as stream:
        json.dump(result, stream, allow_nan=False, indent=2)
        stream.write("\n")
    write_sidecar(report)
    return result


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
