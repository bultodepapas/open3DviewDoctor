"""Link original T2 slices to a shared point in a local physical reference frame."""

import argparse
import base64
import io
import json
import re
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from trasluz.core.hashing import sha256_file, verify_sidecar, write_sidecar
from trasluz.core.volume import load_nifti

HERE = Path(__file__).resolve().parent


def seed_points(mesh_path, affine, shape):
    """Length-weighted centroid of each transverse intersection in axial pixel centres."""
    result = [None] * shape[2]
    if not mesh_path.exists():
        return result
    if Path(str(mesh_path) + ".sha256").exists():
        verify_sidecar(mesh_path)
    with np.load(mesh_path, allow_pickle=False) as src:
        if not {"spinal_canal__v", "spinal_canal__f"}.issubset(src.files):
            return result
        pts = src["spinal_canal__v"]
        faces = src["spinal_canal__f"]
    m = np.linalg.inv(affine)
    tri = (pts @ m[:3, :3].T + m[:3, 3])[faces]
    for k in range(shape[2]):
        high = tri[:, :, 2] > k
        mask = high.any(1) & ~high.all(1)
        flags = high[mask]
        subset = tri[mask]
        if not len(subset):
            continue
        row, col = np.nonzero(flags != np.roll(flags, -1, axis=1))
        a, b = subset[row, col], subset[row, (col + 1) % 3]
        hit = a + (b - a) * ((k - a[:, 2]) / (b[:, 2] - a[:, 2]))[:, None]
        x, y = hit[::2, :2], hit[1::2, :2]
        lengths = np.linalg.norm((x - y) @ affine[:3, :2].T, axis=1)
        if lengths.sum() > 1e-8:
            uv = np.average((x + y) / 2, axis=0, weights=lengths)
            if np.all((uv >= 0) & (uv < shape[:2])):
                result[k] = uv.tolist()
    return result


def direction(axis):
    return "".join(
        ("LPS" if axis[i] > 0 else "RAI")[i]
        for i in np.argsort(-np.abs(axis))[:2]
        if abs(axis[i]) > np.sin(np.deg2rad(20))
    )


def encode(image):
    lo, hi = np.percentile(image.data, [0.05, 99.98])
    if hi <= lo:
        lo, hi = image.data.min(), image.data.max()
    scans = []
    for raw in image.data.T:
        pixels = (
            np.clip((raw.astype(float) - lo) * 255 / max(float(hi - lo), 1e-10), 0, 255)
            .round()
            .astype("u1")
        )
        data = io.BytesIO()
        Image.fromarray(pixels).save(data, "PNG", compress_level=3)
        scans.append(base64.b64encode(data.getvalue()).decode("ascii"))
    return scans


def pack(base, out):
    reg = json.loads((base / "registration.json").read_text())
    acq = out / "acquisition.json"
    if Path(str(acq) + ".sha256").exists():
        verify_sidecar(acq)
    records = json.loads(acq.read_text())
    names = ["source", "cross"] + sorted(
        (n for n, row in reg["series"].items() if re.fullmatch(r"ax[0-9]+", n) and row["accepted"]),
        key=lambda x: int(x[2:]),
    )
    if len(names) < 3 or not reg["series"]["cross"]["accepted"]:
        raise ValueError("Needs three accepted T2 orientations")
    stacks = []
    offset = None
    for name in names:
        path = base / (name + ".nii.gz")
        if sha256_file(path) != reg["inputs"][path.name]:
            raise ValueError("Changed image")
        v = load_nifti(path)
        if not np.isfinite(v.data).all() or not np.allclose(
            v.direction.T @ v.direction, np.eye(3), atol=1e-4
        ):
            raise ValueError("Expected finite orthogonal image")
        m = np.eye(4) if name == "source" else np.asarray(reg["series"][name]["matrix"], float)
        if (
            m.shape != (4, 4)
            or not np.isfinite(m).all()
            or not np.allclose(m[3], [0, 0, 0, 1])
            or not np.allclose(m[:3, :3].T @ m[:3, :3], np.eye(3), atol=1e-6)
            or np.linalg.det(m[:3, :3]) < 0
        ):
            raise ValueError("Expected a rigid registration")
        a = np.linalg.solve(m, v.affine)
        if offset is None:
            offset = a[:3, 3].copy()
        record = records[name]
        thickness = float(record["thickness_mm"])
        if (
            not np.isfinite(thickness)
            or thickness <= 0
            or not record.get("accepted", True)
            or tuple(record.get("shape", v.shape)) != v.shape
            or not np.allclose(record.get("spacing", v.spacing), v.spacing, atol=1e-5)
        ):
            raise ValueError("Acquisition mismatch")
        is_axial = name.startswith("ax")
        seeds = seed_points(out / "final.npz", a, v.shape) if is_axial else []
        a[:3, 3] -= offset
        x, y = v.direction[:, :2].T
        stacks.append(
            {
                "number": int(name[2:]) if is_axial else None,
                "grid": a[:3].tolist(),
                "index": np.linalg.inv(a)[:3].tolist(),
                "shape": v.shape,
                "spacing": v.spacing,
                "thickness": thickness,
                "step": float(1 / np.linalg.norm(np.linalg.inv(a)[2, :3])),
                "seeds": seeds,
                "scans": encode(v),
                "sides": [direction(u) for u in (-x, x, -y, y)],
            }
        )
    template = (HERE / "locator.html").read_text()
    css = (HERE / "projection.html").read_text().split("<style>", 1)[1].split("</style>", 1)[0]
    html = template.replace("/*BASE*/", css).replace(
        "/*TOKENS*/", (HERE.parents[2] / "design/tokens.css").read_text()
    )
    html = html.replace("/*APP*/", (HERE / "locator.js").read_text())
    payload = json.dumps(stacks, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    path = out / "localizador.html"
    with tempfile.NamedTemporaryFile("w", dir=out, delete=False, encoding="utf-8") as f:
        f.write(html.replace("<!--PAYLOAD-->", payload))
    Path(f.name).replace(path)
    write_sidecar(path)
    print("Prepared", len(stacks), "stacks", sum(len(s["scans"]) for s in stacks), "native slices")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("out", type=Path)
    pack(**vars(parser.parse_args()))
