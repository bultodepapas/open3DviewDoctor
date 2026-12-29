"""Prepare display copies of checked Blender pairs. All outputs are private."""

import argparse
import base64
import gzip
import json
import os
import re
import shutil
import sys
from pathlib import Path

import numpy as np

LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB / "gold"))
from reference import document, sealed, surfaces
from seal_gold import candidate, check

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.focus import of_the_spine
from trasluz.core.hashing import sha256_file
from trasluz.export import read_glb


def part(k, xyz, faces, *, guide=False):
    points = np.asarray(xyz, dtype="<f4")
    indices = np.asarray(faces, dtype="<u4")
    if not np.isfinite(points).all() or not len(indices) or indices.max() >= len(points):
        raise ValueError("Invalid surface")
    return {
        "key": k,
        "xyz": base64.b64encode(points.tobytes()).decode("ascii"),
        "faces": base64.b64encode(indices.tobytes()).decode("ascii"),
        "context": not guide and not of_the_spine(k) and not k.startswith(("disc_", "body_")),
        "guide": guide,
    }


def legacy(folder, source):
    registration = document(folder / "registration.json")
    if registration["stacks"]["source"]["hash"] != source:
        raise ValueError("Different registration")
    model, scene = folder / "anatomia.glb", folder / "anatomia.blend"
    if document(folder / "reopened.json")["hash"] != sealed(scene):
        raise ValueError("Unverified Blender scene")
    if (folder / "exports.json").exists():
        digest = document(folder / "exports.json")[model.name]["hash"]
    else:
        digest = document(folder / "export.json")["hash"]
    if digest != sealed(model):
        raise ValueError("Unverified preview")
    return model, scene


def prepare(gold, label, folder):
    guide = None
    if label in ("GOLD 04", "GOLD 05", "GOLD 06"):
        if label == "GOLD 06":
            sys.path.insert(0, str(LAB / "gold06"))
            from release06 import verify as verify_audit

            release = verify_audit(gold["root"], gold["prior"], gold["previous"], folder)
            filename = "gold06.blend"
        elif label == "GOLD 05":
            sys.path.insert(0, str(LAB / "gold05"))
            from release05 import verify as verify_revision

            release = verify_revision(gold["root"], gold["prior"], folder)
            filename = "gold05.blend"
        else:
            sys.path.insert(0, str(LAB / "gold04"))
            from release04 import verify

            release = verify(gold["root"], folder)
            filename = "gold04.blend"
        if release["volume"] != gold["volume"]:
            raise ValueError("Different source volume")
        # The app preview cannot show the plane controls or the uncertainty
        # legend. Keep optional unassigned signal patches in Blender only.
        items = surfaces(folder / "gold.npz")
        parts = [part(k, m.points, m.triangles) for k, m in items.items()]
        if not any(not p["context"] for p in parts):
            raise ValueError("Missing subject")
        return folder / filename, release["files"][filename], parts
    if label == "GOLD 03 Neural":
        sys.path.insert(0, str(LAB / "neural03"))
        from release_neural import manifest

        if document(folder / "neural-release.json") != manifest(gold["root"], folder):
            raise ValueError("Invalid neural release")
        guide = folder / "guides.npz"
        model, scene = gold["root"] / "gold.glb", folder / "neural.blend"
    elif re.fullmatch(r"V1[1234]( [A-Z])?", label):
        model, scene = legacy(folder, gold["volume"])
    else:
        model, digest = candidate(folder, gold["source"])
        if digest != gold["volume"]:
            raise ValueError("Different source volume")
        if label.startswith("GOLD"):
            if check(folder).get("edition", "GOLD 01") != label:
                raise ValueError("Unexpected edition")
            scene = folder / "gold.blend"
        else:
            scene = folder / "scene.blend"
    original = sealed(scene)
    nodes, _ = read_glb(model)
    parts = [part(k, gltf_m_to_lps_mm(n.points), n.triangles) for k, n in nodes.items()]
    if guide:
        parts.extend(part(k, m.points, m.triangles, guide=True) for k, m in surfaces(guide).items())
    if not any(not p["context"] for p in parts):
        raise ValueError("Missing subject")
    return scene, original, parts


def build(reference, choices, output):
    gold = check(reference)
    if gold.get("edition") != "GOLD 03":
        raise ValueError("Expected the sealed reference")
    if "GOLD 05" in choices and "GOLD 04" not in choices:
        raise ValueError("Include the verified GOLD 04 parent for GOLD 05")
    if "GOLD 06" in choices and "GOLD 05" not in choices:
        raise ValueError("Include the verified GOLD 05 parent for GOLD 06")
    output.mkdir(mode=0o700)
    entries = {}
    for label, folder in choices.items():
        if not re.fullmatch(r"GOLD 0[123]( Neural)?|GOLD 0[456]|V1[1-6]( [A-H][12]?)?", label):
            raise ValueError("Unsupported edition")
        slug = label.lower().replace(" ", "-")
        context = {**gold, "root": reference}
        if label in ("GOLD 05", "GOLD 06"):
            context["prior"] = Path(choices["GOLD 04"])
        if label == "GOLD 06":
            context["previous"] = Path(choices["GOLD 05"])
        scene, expected, parts = prepare(context, label, Path(folder))
        target = output / slug
        target.mkdir()
        shutil.copyfile(scene, target / "scene.blend")
        if sha256_file(target / "scene.blend") != expected:
            raise ValueError("Scene changed")
        preview = target / "preview.json.gz"
        with gzip.open(preview, "wt", compresslevel=2) as stream:
            json.dump(
                {"version": 1, "edition": label, "parts": parts}, stream, separators=(",", ":")
            )
        entries[slug] = {
            "label": label,
            "scene.blend": expected,
            preview.name: sha256_file(preview),
        }
    (output / "index.json").write_text(
        json.dumps({"format": 1, "source": gold["volume"], "entries": entries})
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("choices", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    build(args.reference, json.loads(args.choices.read_text()), args.output)
