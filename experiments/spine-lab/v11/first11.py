"""Build the first surface and stop with a checksum-bound visual review request."""

import json
import re
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v10"))
from choose10 import measured
from fit9 import constrain, rowdot
from fusion10 import compatible, read, save, verified, verify_sidecar

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import Volume, load_nifti
from trasluz.simulate.section import Plane, contours

ROOT = HERE.parents[2] / "data" / "spine-lab"
TOKEN = re.compile(r"^[A-Za-z0-9_-]+$")


def folder(name):
    if not TOKEN.fullmatch(name) or (ROOT / name).is_symlink():
        raise ValueError("Unsafe study tag")
    return ROOT / name


def put(path, obj):
    with path.open("x") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, allow_nan=False)
    return write_sidecar(path)


def volpath(source, group):
    if not TOKEN.fullmatch(group):
        raise ValueError("Invalid group")
    return source / "ingest/volumes" / (group + ".nii.gz")


def volume(source, group, phase):
    path = volpath(source, group)
    verify_sidecar(path)
    v = load_nifti(path)
    return split_volume(v, phase)


def split_volume(v, phase):
    # Keep the native index and interval. Suppressed slices have zero gradient at every scale.
    if phase not in (0, 1):
        raise ValueError("Expected review (0) or audit (1)")
    masked = np.zeros_like(v.data)
    masked[:, :, phase::2] = v.data[:, :, phase::2]
    return Volume(masked, v.affine)


def score(source, reg, groups, candidates, phase):
    rows = {}
    for name in groups:
        r = reg["stacks"][name]
        if not r["accepted"]:
            raise ValueError("Unreliable registration")
        im = volume(source, name, phase)
        rows[name] = measured(candidates, im, np.asarray(r["matrix"]), r["thickness"], phase)
        if any((i - 1) % 2 != phase for row in rows[name].values() for i in row["slices"]):
            raise ValueError("Incorrect split")
    return rows


def bundle(source, series):
    paths = [
        source / name
        for name in (
            "guide.json",
            "registration.json",
            "cards.json",
            "baseline.npz",
            "candidate.npz",
            "trial-v9.npz",
        )
    ] + [volpath(source, name) for name in series]
    return {p.relative_to(source).as_posix(): verify_sidecar(p) for p in paths}


def english(label):
    names = {
        "Sagital": "Sagittal",
        "Vértebra": "Vertebra",
        "Sacro": "Sacrum",
        "Disco": "Disc",
        "Paravertebral": "Paraspinal",
        "Coxal": "Hip bone",
        "Fémur": "Femur",
        "Glúteo mayor": "Gluteus maximus",
        "Glúteo medio": "Gluteus medius",
        "Glúteo menor": "Gluteus minimus",
    }
    for a, b in names.items():
        label = label.replace(a, b)
    return label


def seed(original, hybrid, selection):
    """V9 is the prior. A V10 choice may pull it a third of the way to its selected shape."""
    n = original.point_normals()
    motion = (2 * compatible(original, hybrid) + compatible(original, selection)) / 3
    if np.max(np.linalg.norm(motion, axis=1)) > 0.160001:
        raise ValueError("Unexpected prior motion")
    m, stats = constrain(original, rowdot(motion, n), np.ones(len(n)), n)
    if stats["roughness_pct"] > 4:
        raise ValueError("Excessive roughness")
    return m, stats


def draw_sheet(source, out, sid, cards, parts, meta, reg, rows):
    """Two representative review slices. Pixels on the left, matching centre sections on the right."""
    available = [r for r in cards if r["series"] == sid and r["accepted"] and r["slice"] % 2]
    if not available:
        raise ValueError("Missing review planes")
    available.sort(key=lambda x: x["slice"])
    ranking = []
    for card in available:
        j = card["slice"]
        seen = sum(j in r["slices"] for r in rows.values())
        ranking.append((seen, -abs(j - reg["planes"] / 2 - 0.5), j))
    rankmax = max(ranking)[-1]
    second = max((a for a in ranking if a[-1] != rankmax), default=None)
    chosen = [rankmax] + ([second[-1]] if second else [])
    picks = [r for r in available if r["slice"] in chosen]
    panel = Image.new("RGB", (1060, 554 * len(picks)), "#0b1721")
    draw = ImageDraw.Draw(panel)
    font = ImageFont.load_default(size=18)
    result = []
    for idx, row in enumerate(picks):
        path = source / row["file"]
        verify_sidecar(path)
        with Image.open(path) as img:
            if list(img.size) != row["size"]:
                raise ValueError("Image extent mismatch")
            scale = 510 / max(img.size)
            w, h = [round(a * scale) for a in img.size]
            raw = img.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
        x = (530 - w) // 2
        y = idx * 554 + 36 + (510 - h) // 2
        panel.paste(raw, (x, y))
        panel.paste(raw, (x + 530, y))
        draw.text((10, idx * 554 + 5), row["label"] + "   /   MRI", fill="#deeef7", font=font)
        draw.text(
            (540, idx * 554 + 5),
            "Pass 1   /   bone · disc · fixed context",
            fill="#83e9db",
            font=font,
        )
        plane = Plane(np.empty(row["size"], "u1"), np.array(row["matrix"]), reg["thickness"])
        seen = []
        for k, m in parts.items():
            d = meta[k]
            if not d["target"] and d["kind"] != "bone":
                continue
            lines = contours(m, plane)
            if lines:
                seen.append(k)
            color = ("#ffd183" if d["kind"] == "disc" else "#6df8dc") if d["target"] else "#99a8ba"
            for line in lines:
                points = (line + 0.5) * np.array([w, h]) / row["size"] + [x + 530, y]
                draw.line([tuple(p) for p in points], fill=color, width=1)
        result.append({"slice": row["slice"], "parts": seen, "input": sha256_file(path)})
    path = out / ("review-" + sid + ".png")
    panel.save(path)
    return {"file": path.name, "hash": write_sidecar(path), "samples": result}


def build(source, out, plan):
    reg = verified(source / "registration.json")
    review = plan["review"]
    groups = review + plan["reserve"]
    if len(set(groups)) != len(groups) or len(review) < 2 or reg["home"] in groups:
        raise ValueError("Expected distinct development and audit groups outside the home stack")
    if not all(reg["stacks"][s]["accepted"] for s in groups):
        raise ValueError("Unreliable alignment")
    hashes = bundle(source, [reg["home"], *groups])
    guide = verified(source / "guide.json")
    cards = verified(source / "cards.json")
    guide.update(title=plan["title"], home=reg["home"])
    for d in guide["parts"].values():
        d["label"] = english(d["label"])
    for r in cards:
        if not re.fullmatch(r"card[A-Za-z0-9_-]*\.png", r["file"]):
            raise ValueError("Unsafe card")
        r["label"] = english(r["label"])
    guide["cards"] = [c for c in cards if c["accepted"]]
    original, hybrid, v10 = [
        read(source / (name + ".npz")) for name in ("baseline", "trial-v9", "candidate")
    ]
    if not original.keys() == guide["parts"].keys() == v10.keys():
        raise ValueError("Part inventory mismatch")
    first = dict(original)
    stats = {}
    for k, d in guide["parts"].items():
        if d["target"]:
            first[k], stats[k] = seed(original[k], hybrid.get(k, original[k]), v10[k])
        elif np.any(compatible(original[k], v10[k])):
            raise ValueError("Unexpected prior context edit")
    out.mkdir(mode=0o700)
    mesh_hash = save(out / "baseline.npz", first)
    art = {"baseline.npz": mesh_hash}
    for name, obj in (("registration", reg), ("guide", guide), ("cards", cards)):
        art[name + ".json"] = put(out / (name + ".json"), obj)
    data = score(source, reg, review, {"v8": {k: first[k] for k in stats}}, 0)
    art["initial.json"] = put(out / "initial.json", data)
    sheets = {
        s: draw_sheet(source, out, s, cards, first, guide["parts"], reg["stacks"][s], data[s])
        for s in review
    }
    req = {
        "state": "PAUSED_FOR_VISUAL_REVIEW",
        "version": 11,
        "mesh": mesh_hash,
        "targets": list(stats),
        "sheets": sheets,
        "instructions": (HERE / "review_prompt.md").read_text(),
        "policy": plan,
        "source": source.name,
        "inputs": hashes,
        "artifacts": art,
        "prior": stats,
    }
    fingerprint = put(out / "request.json", req)
    print("PAUSED_FOR_VISUAL_REVIEW", fingerprint, len(stats), flush=True)


def check(out):
    req = verified(out / "request.json")
    source = folder(req["source"])
    for root, table in [(source, req["inputs"]), (out, req["artifacts"])]:
        for name, digest in table.items():
            if verify_sidecar(root / name) != digest:
                raise ValueError("Input changed")
    for row in req["sheets"].values():
        if verify_sidecar(out / row["file"]) != row["hash"]:
            raise ValueError("Review sheet changed")
    return req, source


def copy_cards(source, out):
    for row in verified(out / "cards.json"):
        path = source / row["file"]
        dest = out / path.name
        if dest.exists():
            raise FileExistsError(dest.name)
        expected = verify_sidecar(path)
        shutil.copyfile(path, dest)
        if write_sidecar(dest) != expected:
            raise ValueError("Card copy failure")


if __name__ == "__main__":
    build(folder(sys.argv[1]), folder(sys.argv[2]), json.loads(Path(sys.argv[3]).read_text()))
