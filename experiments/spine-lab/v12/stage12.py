"""Collect registered surfaces and all native planes without altering a previous experiment."""

import json
import re
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
sys.path.insert(0, str(LAB / "v11"))
from web11 import document, sealed, surfaces

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import load_nifti
from trasluz.mesh.surface import mesh_stats

ROOT = LAB.parents[1] / "data/spine-lab"
KEY = re.compile(r"^[A-Za-z0-9_-]+$")


def folder(tag):
    if not KEY.fullmatch(tag) or (ROOT / tag).is_symlink():
        raise ValueError("Invalid local tag")
    return ROOT / tag


def put(path, doc):
    with path.open("x") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False, allow_nan=False)
    return write_sidecar(path)


def original_cards(previous, out, extra):
    """Only the accepted matrices may enter the common 3D scene."""
    out.mkdir(mode=0o700, exist_ok=True)
    cards = document(previous / "cards.json")
    reg = document(previous / "registration.json")
    for c in cards:
        if not re.fullmatch(r"card[A-Za-z0-9_-]+\.png", c["file"]):
            raise ValueError("Card path")
        src = previous / c["file"]
        target = out / c["file"]
        if target.exists():
            raise FileExistsError(target.name)
        shutil.copyfile(src, target)
        if write_sidecar(target) != sealed(src):
            raise ValueError("Card checksum mismatch")
    for info in extra:
        k = info["group"]
        if not KEY.fullmatch(k) or k in reg["stacks"]:
            raise ValueError("Bad stack")
        src = folder(info["folder"])
        entry = json.loads((src / "registration.json").read_text())
        row = entry["series"][k]
        p = src / (k + ".nii.gz")
        if row["accepted"] or sha256_file(p) != entry["inputs"][p.name]:
            raise ValueError("Expected an excluded original volume")
        v = load_nifti(p)
        lo, hi = np.percentile(v.data, [0.1, 99.9])
        if hi <= lo:
            raise ValueError("Insufficient contrast")
        r = {
            "accepted": False,
            "reason": row["reason"],
            "orientation": info["orientation"],
            "seq": info["seq"],
            "planes": v.shape[2],
            "hash": entry["inputs"][p.name],
        }
        reg["stacks"][k] = r
        for j in range(v.shape[2]):
            pixels = np.uint8(
                np.clip((v.data[:, :, j].astype(float) - lo) / (hi - lo), 0, 1) * 255 + 0.5
            ).T
            path = out / ("card" + k + "-" + str(j + 1) + ".png")
            Image.fromarray(pixels).save(path)
            write_sidecar(path)
            mat = v.affine.copy()
            mat[:3, 3] += j * mat[:3, 2]
            cards.append(
                {
                    "file": path.name,
                    "series": k,
                    "slice": j + 1,
                    "size": list(pixels.shape[::-1]),
                    "accepted": False,
                    "matrix": mat.tolist(),
                    "label": f"{r['orientation'].title()} {r['seq']} · {k} · {j + 1}",
                }
            )
    put(out / "cards.json", cards)
    put(out / "registration.json", reg)
    print("Native planes", len(cards), sum(r["accepted"] for r in cards))


def stack_atlas(out, keys):
    """Lossless tiled images with a voxel-centred texture transform for Blender and WebGL."""
    cards = document(out / "cards.json")
    reg = document(out / "registration.json")
    volumes = {}
    for key in keys:
        r = reg["stacks"][key]
        frames = sorted([c for c in cards if c["series"] == key], key=lambda c: c["slice"])
        if not r["accepted"] or [c["slice"] for c in frames] != list(range(1, r["planes"] + 1)):
            raise ValueError("Missing or unlinked planes")
        w, h = frames[0]["size"]
        n = len(frames)
        a = np.array(frames[0]["matrix"])
        cols = int(np.ceil(np.sqrt(n)))
        rows = (n + cols - 1) // cols
        atlas = Image.new("L", (w * cols, h * rows))
        for i, c in enumerate(frames):
            matrix = a.copy()
            matrix[:3, 3] += i * a[:3, 2]
            if not np.allclose(matrix, c["matrix"], atol=1e-5, rtol=0):
                raise ValueError("Irregular native lattice")
            sealed(out / c["file"])
            with Image.open(out / c["file"]) as raw:
                if raw.mode != "L" or raw.size != (w, h):
                    raise ValueError("Card mismatch")
                atlas.paste(raw, ((i % cols) * w, (i // cols) * h))
        path = out / f"atlas-{key}.png"
        atlas.save(path, compress_level=3)
        with Image.open(path) as packed:
            for i, c in enumerate(frames):
                x, y = (i % cols) * w, (i // cols) * h
                with Image.open(out / c["file"]) as raw:
                    if packed.crop((x, y, x + w, y + h)).tobytes() != raw.tobytes():
                        raise ValueError("Stack changed")
        volumes[key] = {
            "file": path.name,
            "size": [w, h, n],
            "tiles": [cols, rows],
            "matrix": a.tolist(),
            "fraction": min(1.0, r["thickness"] / np.linalg.norm(a[:3, 2])),
            "hash": write_sidecar(path),
        }
    put(out / "volumes.json", volumes)
    print("Stack atlases", list(volumes))


def group(kind):
    return {
        "bone": "Spine",
        "disc": "Spine",
        "interface": "Disc junctions",
        "artery": "Vessels",
        "vein": "Vessels",
        "nervous": "Neural context",
        "muscle": "Muscles",
        "fat": "Fat",
        "skin": "Outer surface",
        "organ": "Organs",
        "bowel": "Bowel",
        "cartilage": "Disc junctions",
    }[kind]


def collect(previous, out, folders):
    """Install only vetted additions. The original indexed geometry remains byte-for-byte intact."""
    sources = {}
    original = surfaces(previous / "baseline.npz")
    if document(previous / "request.json")["mesh"] != sealed(previous / "baseline.npz"):
        raise ValueError("Unverified reference")
    meta = document(previous / "guide.json")["parts"]
    all_parts = dict(original)
    for row in meta.values():
        row["origin"] = "reference"
    for name in folders:
        if not KEY.fullmatch(name):
            raise ValueError("Local group required")
        root = out / name
        if root.is_symlink():
            raise ValueError("Unexpected symlink")
        m = surfaces(root / "additions.npz")
        desc = document(root / "parts.json")
        if m.keys() != desc.keys() or m.keys() & all_parts.keys():
            raise ValueError("Inconsistent added labels")
        sources[name] = {
            s: sealed(root / s) for s in ("additions.npz", "parts.json", "metrics.json")
        }
        for key, item in desc.items():
            item["origin"] = name
            item["target"] = False
            meta[key] = item
        all_parts.update(m)
    raw = {}
    for key, m in all_parts.items():
        d = meta[key]
        d["layer"] = group(d["kind"])
        if d["origin"] == "reference":
            d["scope"] = (
                "Inherited reference estimate"
                if d["kind"] not in ("muscle", "nervous")
                else "Partial reference context"
            )
        elif d["kind"] == "interface":
            d["scope"] = "Inferred junction · not measured cartilage"
        elif d["kind"] == "fat":
            d["scope"] = "Open surfaces · candidate fat band"
        elif d["kind"] == "skin":
            d["scope"] = "External contour · skin thickness unknown"
        elif d["kind"] == "bowel":
            d["scope"] = "Local pooled estimate · no inferred continuity"
            d["color"] = [0.93, 0.63, 0.48]
        else:
            d["scope"] = "Provisional boundary · coronal estimate"
            if d["kind"] == "bone":
                d["layer"] = "Pelvic bone"
            if d["kind"] == "organ":
                d["color"] = [0.59, 0.28, 0.47]
        if d["origin"] != "reference" and d["kind"] != "interface":
            d["scope"] = d.get("evidence_scope", d["scope"])
        if d["kind"] == "muscle" and d["origin"] == "reference":
            d["color"] = [0.78, 0.36, 0.29]
        if d["kind"] == "interface":
            d["color"] = [0.71, 0.86, 0.75]

        d["vertices"] = len(m.points)
        d["faces"] = len(m.triangles)
        s = mesh_stats(m)
        d["open"] = bool(s.open_edges)
        if s.crowded_edges or (not s.watertight and d["kind"] not in ("skin", "fat")):
            raise ValueError(f"Review topology of {key}")
        if s.watertight and s.signed_volume_mm3 <= 0:
            raise ValueError(f"Review winding of {key}")
        if not np.all(np.linalg.norm(m.area_vectors(), axis=1) > 1e-12):
            raise ValueError(f"Collapsed triangle {key}")
        raw[key + "__v"] = m.points
        raw[key + "__f"] = m.triangles.astype("<i4")
    path = out / "assembly.npz"
    with path.open("xb") as f:
        np.savez_compressed(f, **raw)
    digest = write_sidecar(path)
    for k, m in surfaces(path).items():
        if not np.array_equal(m.points, all_parts[k].points) or not np.array_equal(
            m.triangles, all_parts[k].triangles
        ):
            raise ValueError("Geometry changed during assembly")
    cards = document(out / "cards.json")
    put(
        out / "guide.json",
        {
            "sources": sources,
            "reference": sealed(previous / "baseline.npz"),
            "assembly": digest,
            "parts": meta,
            "cards": [c for c in cards if c["accepted"]],
            "home": document(out / "registration.json")["home"],
        },
    )
    print("Surfaces", len(meta), sum(d["faces"] for d in meta.values()))


if __name__ == "__main__":
    mode, origin, dest, *args = sys.argv[1:]
    if mode == "prepare":
        plan = json.loads(Path(args[0]).read_text())
        original_cards(folder(origin), folder(dest), plan["extra"])
        stack_atlas(folder(dest), plan["volumes"])
    elif mode == "assemble":
        collect(folder(origin), folder(dest), args)
    else:
        raise ValueError("Expected prepare or assemble")
