"""Add image-pattern checks to the sealed paired review. Never change a scene."""

import argparse
import base64
import gzip
import io
import json
import os
from pathlib import Path

import cord_local
import nerve_local
import nerve_view
import numpy as np
import profile23
from assess import private_output
from inputs import CORE, document, sealed
from PIL import Image
from reference import BONES, put

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.structures import State, Tier
from trasluz.export import read_glb
from trasluz.mesh import TriangleMesh


def unpack(page):
    tag = '<script type="application/json" id="payload">'
    if page.count(tag) != 1:
        raise ValueError("Missing review payload")
    return json.loads(page.partition(tag)[2].partition("</script>")[0])


def patterns(data):
    for row in data["paths"].values():
        statuses = []
        for pair in row["pairs"]:
            votes = []
            for hit in pair:
                raw = base64.b64decode(hit["pic"], validate=True)
                with Image.open(io.BytesIO(raw), formats=["PNG"]) as im:
                    votes.append(profile23.assess(np.asarray(im), hit["uv"], hit["pitch"]))
            statuses.append(profile23.verdict(votes))
        row["patterns"] = statuses
    return data


def check_node(node, item, group):
    if (
        node.extras["tier"] != Tier.D.value
        or node.extras["state"] != State.CARE.value
        or item["group"] != group
        or item["n"] != len(node.points)
    ):
        raise ValueError("Incompatible display layer")
    contents = gzip.decompress(base64.b64decode(item["buf"], validate=True))
    if contents != (
        gltf_m_to_lps_mm(node.points).astype("<f4").tobytes()
        + node.triangles.astype("<u4").tobytes()
    ):
        raise ValueError("Altered geometry in viewer")


def check_pairs(record, row):
    if record["reason"] != row["status"] or not row["pairs"]:
        raise ValueError("Unmatched route")
    hits = record["after" if row["status"] == "refined" else "before"]["hits"]
    lookup = {(h["card"], h["index"]): h for h in hits}
    ordered = sorted(record["pairs"], key=lambda p: p[2])
    for pair, (a, b, i, j) in zip(row["pairs"], ordered, strict=True):
        for hit, key, stack in zip(pair, ((a, i), (b, j)), ("t1", "source"), strict=True):
            h = lookup[key]
            if h["series"] != stack or h["xyz"] != hit["xyz"] or h["slice"] != hit["slice"]:
                raise ValueError("Changed crossing")


def bind(parent, cord):
    private_output(parent)
    private_output(cord)
    if not (cord / "checked.json").is_file():
        raise ValueError("Complete the cord checks before packaging")
    scene = nerve_local.verify(parent)
    checked = cord_local.verify(cord)
    receipt = sealed(parent / "index.html")
    audit = document(parent / "audit.json")
    prior = document(cord / "audit.json")["inputs"]
    if (
        prior["scene"] != scene
        or prior["parent"] != sealed(parent / "model.glb")
        or any(prior[k] != audit[k] for k in ("manifest", "reference", "sources"))
        or prior["assembly"] != audit["context"]["assembly"]
    ):
        raise ValueError("Different source scene")
    data = unpack((parent / "index.html").read_text())
    nodes, meta = read_glb(parent / "model.glb")
    combined, other = read_glb(cord / "context/model.glb")
    guides = {k for k, v in audit["curves"].items() if v["displayed"]}
    extras = audit["context"]["accepted"]
    groups = {k: "bone" if k in BONES else "disc" for k in CORE}
    groups.update({k: "guide" for k in guides})
    shared = set(groups)
    groups.update({k: nerve_view.GROUPS[v["kind"]] for k, v in extras.items()})
    key = cord_local.CORD
    if (
        data["synthetic"] is not False
        or nodes.keys() != groups.keys()
        or data["paths"].keys() != guides
        or data["parts"].keys() != nodes.keys()
        or combined.keys() != shared | {key}
        or key in nodes
        or any(
            m["source_sha256"] != audit["sources"]["source"]
            or m["illustration"] is not True
            or m["measured"] is not False
            for m in (meta, other)
        )
    ):
        raise ValueError("Mismatched assemblies")
    for k, n in nodes.items():
        item = data["parts"][k]
        check_node(n, item, groups[k])
        if k in shared:
            check_node(combined[k], item, groups[k])
        if k in guides:
            check_pairs(audit["curves"][k], data["paths"][k])
    node = combined[key]
    mesh = TriangleMesh(gltf_m_to_lps_mm(node.points), node.triangles)
    data["parts"][key] = nerve_view.geometry(mesh, "cord")
    check_node(node, data["parts"][key], "cord")
    if receipt != sealed(parent / "index.html"):
        raise ValueError("Changed review file")
    return data, {"neural_scene": scene, "cord_receipt": checked, "viewer": receipt}


def build(parent, cord, out):
    private_output(out)
    if out.exists():
        raise FileExistsError("Use a fresh destination")
    data, receipt = bind(parent, cord)
    content = nerve_view.render(patterns(data))
    copy = unpack(content)
    if copy["paths"] != data["paths"] or copy["parts"] != data["parts"]:
        raise ValueError("Changed review during packaging")
    out.mkdir(mode=0o700)
    file = out / "index.html"
    with file.open("x") as f:
        f.write(content)
    receipt.update(
        view=write_sidecar(file),
        illustration=True,
        geometry_changed=False,
        sources={
            n: sha256_file(Path(__file__).with_name(n))
            for n in (
                "profile23.py",
                "profile_review.py",
                "nerve_view.py",
                "nerve_view.js",
                "nerve_view.html.in",
            )
        },
    )
    put(out / "receipt.json", receipt)
    if document(out / "receipt.json")["view"] != sealed(file):
        raise ValueError("Output hash mismatch")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("parent", "cord", "out"):
        parser.add_argument(key, type=Path)
    build(**vars(parser.parse_args()))
