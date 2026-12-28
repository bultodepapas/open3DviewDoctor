"""Package local MR slices and model sections without metadata or external services."""

import argparse
import base64
import io
import json
import re
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import load_nifti
from trasluz.mesh.surface import TriangleMesh

HERE = Path(__file__).resolve().parent
DESIGN = HERE.parents[2] / "design"
PART = re.compile(
    r"vertebrae_[CTL]\d+|intervertebral_disc_[CTL]\d+_[CTLS]\d+|sacrum|spinal_canal|spinal_cord"
)


def load_meshes(path):
    with np.load(path, allow_pickle=False) as z:
        result = {}
        for name in z.files:
            if not name.endswith("__v"):
                continue
            key = name[:-3]
            if not PART.fullmatch(key):
                raise ValueError("Unrecognised part")
            result[key] = TriangleMesh(z[name], z[key + "__f"])
        if not result:
            raise ValueError("Empty mesh set")
        return result


def clip(lines, shape):
    """Clip segments to the field of view before ranking or displaying changes."""
    origin = lines[:, 0]
    vector = lines[:, 1] - origin
    enter = np.zeros(len(lines))
    leave = np.ones(len(lines))
    for axis, extent in enumerate(shape):
        a, d = origin[:, axis], vector[:, axis]
        parallel = d == 0
        leave[parallel & ((a < -0.5) | (a > extent - 0.5))] = -1
        nz = ~parallel
        t0 = (-0.5 - a[nz]) / d[nz]
        t1 = (extent - 0.5 - a[nz]) / d[nz]
        enter[nz] = np.maximum(enter[nz], np.minimum(t0, t1))
        leave[nz] = np.minimum(leave[nz], np.maximum(t0, t1))
    valid = (enter < leave) & np.any(vector != 0, axis=1)
    t = np.stack((enter[valid], leave[valid]), axis=1)
    return origin[valid, None] + vector[valid, None] * t[:, :, None]


def sections(mesh, image, matrix):
    """Exact plane intersections in image pixel coordinates. Pixel (0,0) denotes a centre."""
    pts = image.patient_to_index(mesh.points @ matrix[:3, :3].T + matrix[:3, 3])
    z = pts[:, 2]
    faces = mesh.triangles
    zs = z[faces]
    lo, hi = zs.min(1), zs.max(1)
    for plane in range(image.shape[2]):
        tri = faces[(lo <= plane) & (hi > plane)]
        if not len(tri):
            continue
        above = z[tri] > plane
        ends = []
        for side in [False, True]:
            row, col = np.nonzero((above == side) & (np.roll(above, -1, axis=1) != side))
            a, b = tri[row, col], tri[row, (col + 1) % 3]
            t = (plane - z[a]) / (z[b] - z[a])
            ends.append(pts[a, :2] + t[:, None] * (pts[b, :2] - pts[a, :2]))
        lines = clip(np.stack(ends, axis=1), image.shape[:2])
        if len(lines):
            yield plane, lines


def discrepancy(a, b, spacing):
    """Approximate symmetric contour separation for navigation, never a truth score.

    Sample both contours at roughly 0.25 mm, then project each sample onto nearby
    segments. This keeps a dense triangulation from dominating the ranking.
    """

    def directed(source, target):
        source = source * spacing
        target = target * spacing
        lengths = np.linalg.norm(source[:, 1] - source[:, 0], axis=1)
        end = np.cumsum(lengths)
        pos = np.arange(max(1, int(end[-1] / 0.25))) + 0.5
        pos *= end[-1] / len(pos)
        i = np.searchsorted(end, pos)
        t = (end[i] - pos) / np.maximum(1e-10, lengths[i])
        sample = source[i, 1] + t[:, None] * (source[i, 0] - source[i, 1])
        near = cKDTree(target.mean(1)).query(sample, k=[1, 2, 3, 4])[1]
        edges = target[np.minimum(near, len(target) - 1)]
        direction = edges[:, :, 1] - edges[:, :, 0]
        diff = sample[:, None] - edges[:, :, 0]
        scale = np.sum(direction * diff, axis=2) / np.maximum(1e-10, np.sum(direction**2, axis=2))
        residual = diff - direction * scale.clip(0, 1)[:, :, None]
        return np.linalg.norm(residual, axis=2).min(1), sample / spacing

    ab, ba = directed(a, b), directed(b, a)
    d = np.concatenate((ab[0], ba[0]))
    points = np.concatenate((ab[1], ba[1]))
    at = np.argsort(d)[int(0.95 * (len(d) - 1))]
    return float(d[at]), points[at].round(3).tolist()


def letters(direction):
    return "".join(
        ("LPS" if direction[i] > 0 else "RAI")[i]
        for i in np.argsort(-np.abs(direction))[:2]
        if abs(direction[i]) > np.sin(np.deg2rad(20))
    )


def encode_image(pixels, low, high):
    display = (
        np.clip((pixels.astype(float) - low) * 255 / (high - low), 0, 255).round().astype("u1")
    )
    stream = io.BytesIO()
    Image.fromarray(display.T).save(stream, "PNG", compress_level=3)
    return base64.b64encode(stream.getvalue()).decode("ascii")


def stack(image, matrix, models, title):
    if not (
        matrix.shape == (4, 4)
        and np.isfinite(matrix).all()
        and np.allclose(matrix[3], [0, 0, 0, 1])
        and np.allclose(matrix[:3, :3].T @ matrix[:3, :3], np.eye(3), atol=1e-6)
        and np.linalg.det(matrix[:3, :3]) > 0
    ):
        raise ValueError("A proper rigid registration is required")
    if not np.isfinite(image.data).all():
        raise ValueError("Non-finite image")
    low, high = np.percentile(image.data, [0.05, 99.98])
    if high <= low:
        low, high = np.min(image.data), np.max(image.data)
    if high <= low:
        high = low + 1
    layers = [[{} for _ in models] for _ in range(image.shape[2])]
    for n, model in enumerate(models):
        for key, mesh in model.items():
            for plane, lines in sections(mesh, image, matrix):
                layers[plane][n][key] = lines
    scans = []
    for plane, paths in enumerate(layers):
        if not any(paths):
            continue
        _, prev, last = paths
        delta = {}
        for key in sorted(prev.keys() & last.keys()):
            score, point = discrepancy(prev[key], last[key], np.array(image.spacing[:2]))
            if score > 1e-4:
                delta[key] = [round(score, 6), *point]
        # Fractions of pixels stay in IEEE float32. No medical metadata or transforms leave.
        scans.append(
            {
                "index": plane + 1,
                "png": encode_image(image.data[:, :, plane], low, high),
                "paths": [
                    {
                        k: base64.b64encode(a.astype("<f4").tobytes()).decode("ascii")
                        for k, a in group.items()
                    }
                    for group in paths
                ],
                "delta": delta,
            }
        )
    x, y = image.direction[:, :2].T
    return {
        "title": title,
        "width": image.shape[0],
        "height": image.shape[1],
        "aspect": image.spacing[1] / image.spacing[0],
        "count": image.shape[2],
        "sides": [letters(v) for v in (-x, x, -y, y)],
        "scans": scans,
    }


def pack(base: Path, out: Path):
    reg = json.loads((base / "registration.json").read_text())
    models = [load_meshes(out / (name + ".npz")) for name in ("reference", "previous", "final")]
    names = {"source": "Sagital T2", "cross": "Coronal T2", "stir": "Sagital STIR"}
    names.update(
        {k: "Axial T2 · grupo " + k[2:] for k in reg["series"] if re.fullmatch(r"ax\d+", k)}
    )
    stacks = []
    for key, title in names.items():
        record = reg["series"].get(key, {})
        if key != "source" and record.get("accepted") is not True:
            continue
        path = base / (key + ".nii.gz")
        if reg["inputs"][path.name] != sha256_file(path):
            raise ValueError("An input changed after registration")
        matrix = np.eye(4) if key == "source" else np.array(record["matrix"], dtype=float)
        result = stack(load_nifti(path), matrix, models, title)
        if result["scans"]:
            stacks.append(result)
    if not stacks:
        raise ValueError("No contours in the registered volumes")
    template = (HERE / "review.html").read_text()
    html = template.replace("/*TOKENS*/", (DESIGN / "tokens.css").read_text())
    html = html.replace("<!--ICONS-->", (DESIGN / "icons.svg").read_text())
    html = html.replace("/*APP*/", (HERE / "review.js").read_text())
    payload = json.dumps(stacks, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    with tempfile.NamedTemporaryFile("w", dir=out, encoding="utf-8", delete=False) as f:
        f.write(html.replace("<!--PAYLOAD-->", payload))
    Path(f.name).replace(out / "cortes.html")
    print(
        "Saved offline contour viewer",
        len(stacks),
        "series",
        sum(len(s["scans"]) for s in stacks),
        "slices",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    pack(args.base, args.out)
