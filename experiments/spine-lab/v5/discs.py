"""Inspect V4 and V5 disc sections on the same original, frozen acquisition planes."""

import argparse
import base64
import json
import re
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from trasluz.core.hashing import sha256_file, sidecar_path, verify_sidecar, write_sidecar
from trasluz.core.volume import Volume, load_nifti
from trasluz.mesh.surface import TriangleMesh

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from review.pack import DESIGN, encode_image, letters, sections
from v4.forward import project

DISC = re.compile(r"intervertebral_disc_([CTL][0-9]{1,2})_([CTLS][0-9]{1,2})")
CANAL = "spinal_canal"


def load_model(path):
    """Whitelist only disc labels and the canal. Omit archive metadata and other parts."""
    if sidecar_path(path).exists():
        verify_sidecar(path)
    result = {}
    with np.load(path, allow_pickle=False) as z:
        for key in sorted({k[:-3] for k in z.files if k.endswith(("__v", "__f"))}):
            disc = DISC.fullmatch(key)
            if not disc and key != CANAL:
                continue
            if not {key + "__v", key + "__f"}.issubset(z.files):
                raise ValueError("Unpaired disc or canal mesh")
            triangles = z[key + "__f"]
            if triangles.dtype.kind not in "iu":
                raise ValueError("Invalid triangle indices")
            label = "–".join(disc.groups()) if disc else CANAL
            result[label] = TriangleMesh(z[key + "__v"], triangles)
    return result


def pieces(lines, spacing):
    """Subdivide in physical space to avoid favouring densely tessellated regions."""
    lengths = np.linalg.norm((lines[:, 1] - lines[:, 0]) * spacing, axis=1)
    count = np.maximum(1, np.ceil(lengths / 0.35).astype(int))
    idx = np.repeat(np.arange(len(lines)), count)
    n = count[idx]
    t = (np.arange(len(idx)) - (count.cumsum() - count)[idx]) / n
    delta = (lines[:, 1] - lines[:, 0])[idx]
    first = lines[idx, 0] + t[:, None] * delta
    return np.stack([first, first + delta / n[:, None]], axis=1), lengths[idx] / n


def near_arc(lines, canal, spacing):
    """Visual aid only. Highlight the closest fifth by length on this acquired plane."""
    edges, weights = pieces(lines, spacing)
    reference, _ = pieces(canal, spacing)
    tree = cKDTree(reference.mean(axis=1) * spacing)
    order = np.argsort(tree.query(edges.mean(axis=1) * spacing)[0])
    end = np.searchsorted(weights[order].cumsum(), weights.sum() / 5)
    return edges[order[: end + 1]]


def buffer(lines):
    return base64.b64encode(lines.astype("<f4").tobytes()).decode("ascii")


def shadows(mesh, image, matrix, thickness, cut, axial=False):
    """Integrate through the acquired slab. Store cropped 8-bit alpha for visible cuts."""
    if mesh is None or thickness is None:
        return {}
    candidates = cut.keys()
    if axial:
        # The slab can intersect a disc even when every central plane misses it.
        z = image.patient_to_index(mesh.points @ matrix[:3, :3].T + matrix[:3, 3])[:, 2]
        radius = thickness / (2 * image.spacing[2])
        candidates = range(
            max(0, int(np.ceil(z.min() - radius))),
            min(image.shape[2], int(np.floor(z.max() + radius)) + 1),
        )
    if not candidates:
        return {}
    first, end = min(candidates), max(candidates) + 1
    affine = image.affine.copy()
    affine[:3, 3] = image.index_to_patient([0, 0, first])
    volume = Volume(image.data[:, :, first:end], affine)
    coverage = project(mesh, volume, matrix, thickness, sigma_mm=0)
    result = {}
    for k in candidates:
        plane = coverage[:, :, k - first]
        # Threshold each model independently in mm² before display quantisation.
        if k not in cut and plane.sum(dtype=float) * np.prod(image.spacing[:2]) < 1.0:
            continue
        alpha = np.rint(255 * plane).astype("u1")
        x, y = np.nonzero(alpha)
        if not len(x):
            continue
        i, j = int(x.min()), int(y.min())
        patch = alpha[i : x.max() + 1, j : y.max() + 1].T
        result[k] = [
            i,
            j,
            patch.shape[1],
            patch.shape[0],
            base64.b64encode(patch.tobytes()).decode("ascii"),
        ]
    return result


def stack(image, matrix, models, name, title, origin, thickness=None):
    if (
        matrix.shape != (4, 4)
        or not np.isfinite(matrix).all()
        or not np.allclose(matrix[3], [0, 0, 0, 1])
        or not np.allclose(matrix[:3, :3].T @ matrix[:3, :3], np.eye(3), atol=1e-6)
        or np.linalg.det(matrix[:3, :3]) <= 0
    ):
        raise ValueError("Expected a rigid registration")
    if not np.isfinite(image.data).all() or not np.allclose(
        image.direction.T @ image.direction, np.eye(3), atol=1e-4
    ):
        raise ValueError("Expected a finite orthogonal image")
    spacing = np.asarray(image.spacing[:2])
    layers = [{k: dict(sections(m, image, matrix)) for k, m in group.items()} for group in models]
    by_plane = {}
    levels = {}
    for label in sorted((layers[0].keys() | layers[1].keys()) - {CANAL}):
        cuts = [group.get(label, {}) for group in layers]
        planes = sorted(cuts[0].keys() | cuts[1].keys())
        masks = [
            shadows(model.get(label), image, matrix, thickness, cut, name.startswith("ax"))
            for model, cut in zip(models, cuts, strict=True)
        ]
        visible = sorted(set(planes) | masks[0].keys() | masks[1].keys())
        if not visible:
            continue
        if planes:
            points = np.concatenate([lines for cut in cuts for lines in cut.values()]).reshape(
                -1, 2
            )
        else:
            points = np.array(
                [
                    [[x, y], [x + w - 1, y + h - 1]]
                    for mask in masks
                    for x, y, w, h, _ in mask.values()
                ]
            ).reshape(-1, 2)
        low, high = points.min(0), points.max(0)
        # Stable framing throughout navigation, shared by both models.
        central = planes or visible
        mid = (central[0] + central[-1]) / 2
        common = cuts[0].keys() & cuts[1].keys()
        start = min(sorted(common) or central, key=lambda k: abs(k - mid))
        levels[label] = {
            "center": ((low + high) / 2).tolist(),
            "span": float(((high - low) * spacing).max()),
            "start": start,
            "central": bool(planes),
            # Prefer a substantial section over a tangential glimpse from another group.
            "field": max(
                (
                    float(np.prod(np.ptp(lines.reshape(-1, 2), axis=0) * spacing))
                    for cut in cuts
                    for lines in cut.values()
                ),
                default=0.0,
            ),
        }
        for k in visible:
            contours = []
            for cut, group, mask in zip(cuts, layers, masks, strict=True):
                if k not in cut:
                    contours.append({"shadow": mask[k]} if k in mask else None)
                    continue
                path = {"line": buffer(cut[k])}
                if k in mask:
                    path["shadow"] = mask[k]
                canal = group.get(CANAL, {}).get(k)
                if canal is not None:
                    path["arc"] = buffer(near_arc(cut[k], canal, spacing))
                contours.append(path)
            by_plane.setdefault(k, {})[label] = contours
    if not levels:
        return None
    lo, hi = np.percentile(image.data, [0.05, 99.98])
    if hi <= lo:
        lo, hi = float(image.data.min()), float(image.data.max())
    frames = [
        {
            "k": k,
            "png": encode_image(image.data[:, :, k], lo, hi if hi > lo else lo + 1),
            "discs": discs,
        }
        for k, discs in sorted(by_plane.items())
    ]
    # Only relative coordinates are required to draw the line shared by two acquired planes.
    grid = np.linalg.solve(matrix, image.affine)
    grid[:3, 3] -= origin
    x, y = image.direction[:, :2].T
    return {
        "name": name,
        "title": title,
        "levels": levels,
        "frames": frames,
        "shape": image.shape,
        "spacing": spacing.tolist(),
        "thickness": thickness,
        "grid": grid.tolist(),
        "index": np.linalg.inv(grid).tolist(),
        "sides": [letters(d) for d in (-x, x, -y, y)],
    }


def pack(base: Path, out: Path):
    registration = base / "registration.json"
    if sidecar_path(registration).exists():
        verify_sidecar(registration)
    audit = out / "pose.json"
    if sidecar_path(audit).exists():
        verify_sidecar(audit)
        if json.loads(audit.read_text())["registration_sha256"]["base"] != sha256_file(
            registration
        ):
            raise ValueError("Registration changed since the pose audit")
    reg = json.loads(registration.read_text())
    acquisition = out / "acquisition.json"
    records = None
    if acquisition.exists() or sidecar_path(acquisition).exists():
        verify_sidecar(acquisition)
        records = json.loads(acquisition.read_text())
    models = [load_model(out / filename) for filename in ("previous.npz", "final.npz")]
    names = {"source": "Sagital T2", "stir": "Sagital STIR", "t1": "Sagital T1"}
    groups = sorted(
        (k for k in reg["series"] if re.fullmatch(r"ax[0-9]+", k)), key=lambda k: int(k[2:])
    )
    names.update({k: "Axial T2 · grupo " + k[2:] for k in groups})
    names["cross"] = "Coronal T2"
    stacks = []
    for name, title in names.items():
        entry = reg["series"].get(name, {})
        if name != "source" and entry.get("accepted") is not True:
            continue
        path = base / (name + ".nii.gz")
        if sha256_file(path) != reg["inputs"][path.name]:
            raise ValueError("Changed image after registration")
        image = load_nifti(path)
        if name == "source":
            origin = image.affine[:3, 3]
            matrix = np.eye(4)
        else:
            matrix = np.array(entry["matrix"], dtype=float)
        thickness = None
        if records is not None:
            row = records[name]
            thickness = float(row["thickness_mm"])
            if (
                not np.isfinite(thickness)
                or thickness <= 0
                or not row.get("accepted", True)
                or tuple(row.get("shape", image.shape)) != image.shape
                or not np.allclose(row.get("spacing", image.spacing), image.spacing, atol=1e-5)
                or not np.allclose(
                    row.get("direction", image.direction), image.direction, atol=2e-5
                )
            ):
                raise ValueError("Acquisition mismatch")
        result = stack(image, matrix, models, name, title, origin, thickness)
        if result:
            stacks.append(result)
    if not stacks:
        raise ValueError("No visible disc contours on accepted acquisition planes")
    html = (
        (HERE / "discs.html").read_text().replace("/*TOKENS*/", (DESIGN / "tokens.css").read_text())
    )
    html = html.replace("/*APP*/", (HERE / "discs.js").read_text())
    data = json.dumps(stacks, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    path = out / "discos.html"
    with tempfile.NamedTemporaryFile("w", dir=out, encoding="utf-8", delete=False) as f:
        f.write(html.replace("<!--PAYLOAD-->", data))
    Path(f.name).replace(path)
    write_sidecar(path)
    print("Packed", len(stacks), "series and", sum(len(s["frames"]) for s in stacks), "disc slices")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("out", type=Path)
    pack(**vars(parser.parse_args()))
