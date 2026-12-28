"""Pack native axial T1/T2 pairs and MuscleMap labels, never resampling across scans."""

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
FAMILIES = {
    5100: ("Multífido", "#65e5d3"),
    5110: ("Erector de la columna", "#f3bb60"),
    5120: ("Psoas mayor", "#b498ff"),
    5130: ("Cuadrado lumbar", "#ff8898"),
    5140: ("Dorsal ancho", "#65b8ff"),
}


def png(pixels):
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, "PNG", compress_level=3)
    return base64.b64encode(stream.getvalue()).decode("ascii")


def letters(direction):
    return "".join(
        ("LPS" if direction[i] > 0 else "RAI")[i]
        for i in np.argsort(-np.abs(direction))[:2]
        if abs(direction[i]) > np.sin(np.deg2rad(20))
    )


def pose(row):
    if row.get("accepted") is not True or row.get("matrix") is None:
        return None
    m = np.asarray(row["matrix"], dtype=float)
    if (
        m.shape != (4, 4)
        or not np.isfinite(m).all()
        or not np.allclose(m[3], [0, 0, 0, 1])
        or not np.allclose(m[:3, :3].T @ m[:3, :3], np.eye(3), atol=1e-6)
        or np.linalg.det(m[:3, :3]) < 0
    ):
        raise ValueError("Invalid registration")
    return m


def stack(folder, reg, out, name, expected_mask, used):
    raw = folder / (name + ".nii.gz")
    mask = out / "muscles" / name / "mask.nii.gz"
    raw_hash = sha256_file(raw)
    if raw_hash != reg["inputs"][raw.name]:
        raise ValueError("Acquisition changed after registration")
    digest = sha256_file(mask)
    if expected_mask and digest != expected_mask:
        raise ValueError("Prediction changed after consensus")
    if Path(str(mask) + ".sha256").exists():
        verify_sidecar(mask)
    image, labels = load_nifti(raw), load_nifti(mask)
    if not image.same_grid(labels):
        raise ValueError("Prediction grid differs from native image")
    if not np.isfinite(image.data).all() or not np.isfinite(labels.data).all():
        raise ValueError("Non-finite intensities or labels")
    if np.argmax(image.spacing) != 2 or not np.allclose(
        image.direction.T @ image.direction, np.eye(3), atol=1e-4
    ):
        raise ValueError("Expected acquired planes on axis 2")
    # The network also predicts classes outside the lumbar review set.
    if (
        labels.data.min() < 0
        or labels.data.max() > 65535
        or not np.equal(labels.data, np.rint(labels.data)).all()
    ):
        raise ValueError("Expected nonnegative integer labels")
    low, high = np.percentile(image.data, [0.05, 99.98])
    if high <= low:
        low, high = np.min(image.data), np.max(image.data)
    x, y = image.direction[:, :2].T
    scans = []
    for k in range(image.shape[2]):
        raw_pixels = image.data[:, :, k].T.astype(float)
        intensity = (
            np.clip((raw_pixels - low) * 255 / max(float(high - low), 1e-10), 0, 255)
            .round()
            .astype("u1")
        )
        # One transparent layer per muscle family. Preserve the original mask pixels.
        layers = {}
        plane = labels.data[:, :, k].T
        for family, (_, color) in FAMILIES.items():
            active = (plane == family + 1) | (plane == family + 2)
            if not active.any():
                continue
            rgba = np.zeros((*intensity.shape, 4), "u1")
            rgba[active] = [*bytes.fromhex(color[1:]), 255]
            layers[family] = png(rgba)
            used.add(family)
        scans.append({"image": png(intensity), "layers": layers})
    return image, {
        "width": image.shape[0],
        "height": image.shape[1],
        "spacing": image.spacing[:2],
        "sides": [letters(d) for d in (-x, x, -y, y)],
        "scans": scans,
        "image_sha256": raw_hash,
        "mask_sha256": digest,
    }


def geometry(image, matrix):
    affine = image.affine if matrix is None else np.linalg.solve(matrix, image.affine)
    centre = affine[:3, :2] @ ((np.array(image.shape[:2]) - 1) / 2) + affine[:3, 3]
    origins = centre + np.arange(image.shape[2])[:, None] * affine[:3, 2]
    normal = np.cross(affine[:3, 0], affine[:3, 1])
    return origins, normal / np.linalg.norm(normal)


def pair(t1, t2, m1, m2):
    """Nearest symmetric centre-to-plane separation. Cover every T2 and any unused T1."""
    if m1 is None or m2 is None:
        m1 = m2 = None
    a, u = geometry(t1, m1)
    b, v = geometry(t2, m2)
    diff = a[:, None, :] - b[None, :, :]
    dist = (np.abs(diff @ u) + np.abs(diff @ v)) * 0.5
    angle = float(np.degrees(np.arccos(np.clip(abs(u @ v), 0.0, 1.0))))
    # The two scan axes can be reversed relative to one another.
    candidates = [(int(i), j) for j, i in enumerate(dist.argmin(0))]
    present = {i for i, _ in candidates}
    candidates.extend((i, int(j)) for i, j in enumerate(dist.argmin(1)) if i not in present)
    candidates.sort(key=lambda p: p[1])
    limit = max(t1.spacing[2], t2.spacing[2]) * 0.5
    return [
        {
            "t1": i,
            "t2": j,
            "gap": float(dist[i, j]),
            "distant": bool(dist[i, j] > limit or angle > 10),
        }
        for i, j in candidates
    ], angle


def pack(base, axial, out):
    reg2, reg1 = [json.loads((d / "registration.json").read_text()) for d in [base, axial]]
    for f in ("source.nii.gz", "native.nii.gz"):
        if not (
            reg1["inputs"][f]
            == reg2["inputs"][f]
            == sha256_file(base / f)
            == sha256_file(axial / f)
        ):
            raise ValueError("Different registration inputs")
    parts = out / "muscle_parts.json"
    if parts.exists() and Path(str(parts) + ".sha256").exists():
        verify_sidecar(parts)
    records = json.loads(parts.read_text())["groups"] if parts.exists() else {}
    groups = []
    used = set()
    keys = sorted(
        (n for n in reg2["series"] if re.fullmatch(r"ax\d+", n)), key=lambda s: int(s[2:])
    )
    if not keys or {n[2:] for n in keys} != {
        n[3:] for n in reg1["series"] if re.fullmatch(r"fit\d+", n)
    }:
        raise ValueError("Missing partner stack")
    for ax in keys:
        fit = "fit" + ax[2:]
        ref = records.get(ax, {})
        m1 = pose(reg1["series"][fit])
        m2 = pose(reg2["series"][ax])
        accepted = m1 is not None and m2 is not None
        one, t1 = stack(axial, reg1, out, fit, ref.get("hash_t1"), used)
        two, t2 = stack(base, reg2, out, ax, ref.get("hash_t2"), used)
        pairs, angle = pair(one, two, m1, m2)
        groups.append(
            {
                "number": int(ax[2:]),
                "accepted": accepted,
                "t1": t1,
                "t2": t2,
                "pairs": pairs,
                "angle": angle,
            }
        )
        print(ax, len(pairs), "pairs", "registered" if accepted else "independent", flush=True)
    legend = {k: v for k, v in FAMILIES.items() if k in used}
    payload = json.dumps(
        {"groups": groups, "legend": legend}, allow_nan=False, separators=(",", ":")
    )
    template = HERE.joinpath("axial.html").read_text()
    css = (
        HERE.joinpath("projection.html").read_text().split("<style>", 1)[1].split("</style>", 1)[0]
    )
    tokens = (HERE.parents[2] / "design/tokens.css").read_text()
    html = template.replace("/*BASE*/", css).replace("/*TOKENS*/", tokens)
    html = html.replace("/*APP*/", HERE.joinpath("axial.js").read_text())
    path = out / "axiales.html"
    with tempfile.NamedTemporaryFile("w", dir=out, delete=False, encoding="utf-8") as f:
        f.write(html.replace("<!--PAYLOAD-->", payload.replace("<", "\\u003c")))
    Path(f.name).replace(path)
    write_sidecar(path)
    return path


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("base", "axial", "out"):
        p.add_argument(arg, type=Path)
    pack(**vars(p.parse_args()))
