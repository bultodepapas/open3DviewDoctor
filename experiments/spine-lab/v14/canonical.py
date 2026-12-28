"""Assemble a frozen pipeline result and a registered experimental context.

Only the pipeline label map and table define voxel labels. Surface-only
additions and alternate interpretations never enter either one.
"""

import argparse
import shutil
import sys
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v13"))
from prepare13 import document, folder, put, save, sealed, surfaces

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.focus import around_the_spine
from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.structures import State, StructureTable, Tier
from trasluz.core.volume import load_nifti
from trasluz.export import read_glb
from trasluz.mesh.store import MeshManifest, load_mesh_set

CONTEXT = ("renal_", "ilium_", "gluteus_medius_", "gluteus_maximus_")
SHEETS = {"posterior_body_outline", "posterior_subcutaneous_band"}


def context_keys(baseline, candidates):
    """Admit only complementary families. Never assign them a side or a voxel ID."""

    def family(k):
        for token in ("kidney", "renal", "ilium", "hip", "gluteus_medius", "gluteus_maximus"):
            if k == token or k.startswith(token + "_"):
                return {"kidney": "renal", "hip": "ilium"}.get(token, token)
        return k

    taken = {family(k) for k in baseline}
    return [
        k for k in candidates if (k.startswith(CONTEXT) or k in SHEETS) and family(k) not in taken
    ]


def matching(images, stacks, volume, input_sha):
    source = stacks["source"]
    if (
        not source["accepted"]
        or source["hash"] != input_sha
        or images["volume_sha256"] != input_sha
        or tuple(images["shape"]) != volume.shape
        or not np.allclose(source["matrix"], np.eye(4), atol=1e-6, rtol=0)
        or not np.allclose(images["affine_lps"], volume.affine, atol=1e-4, rtol=0)
    ):
        raise ValueError("Source or patient frame differs")


def match_mesh(reference, node):
    if (
        not np.array_equal(node.triangles, reference.triangles)
        or reference.points.shape != node.points.shape
    ):
        raise ValueError("Topology disagrees with the pipeline GLB")
    error = float(np.linalg.norm(reference.points - gltf_m_to_lps_mm(node.points), axis=1).max())
    if not np.isfinite(error) or error >= 1e-4:
        raise ValueError("Surface disagrees with the pipeline GLB")
    return error


def copy_checked(path, destination):
    digest = sealed(path)
    with path.open("rb") as src, destination.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    if write_sidecar(destination) != digest:
        raise ValueError("Copy failed")
    return digest


def original(run, stacks):
    record = document(run / "run.json")
    primary = record["making"]
    seg = run / "segment"
    labels = seg / "labels.nii.gz"
    provenance = document(seg / "provenance.json")
    matching(primary["images"], stacks, load_nifti(labels), provenance["input_sha256"])
    if record["status"] != "complete":
        raise ValueError("Incomplete source")
    for p in (run / "fuse").glob("*/provenance.json"):
        if document(p)["input_sha256"] not in {r["hash"] for r in stacks.values() if r["accepted"]}:
            raise ValueError("Unmatched companion")
    table = {
        s.key: s
        for s in StructureTable.model_validate(document(seg / "structures.json")).structures
    }
    outputs = provenance["outputs"]
    if outputs["structures.json"] != sealed(seg / "structures.json"):
        raise ValueError("Unbound table")
    # Refinement may replace labels.nii.gz. Preserve the original prediction separately.
    raw = seg / "labels-model.nii.gz"
    if outputs["labels.nii.gz"] != sealed(raw if raw.exists() else labels):
        raise ValueError("Unbound segmentation")
    index = run / "mesh" / "meshes.json"
    spec = MeshManifest.model_validate_json(index.read_bytes())
    if spec.labels_sha256 != sealed(labels):
        raise ValueError("Wrong label map")
    for entry in spec.meshes:
        for kind in ("display", "reference"):
            if getattr(entry, kind + "_file") != f"{kind}/{entry.structure.key}.vtp":
                raise ValueError("Unexpected mesh path")
    meshes = load_mesh_set(run / "mesh").meshes
    nodes, _ = read_glb(run / "model.glb")
    if (
        meshes.keys() != nodes.keys()
        or len(spec.meshes) != len(meshes)
        or Counter(n.extras["state"] for n in nodes.values()) != Counter(record["states"])
    ):
        raise ValueError("Inconsistent structure inventory")
    info = {}
    references = {}
    for key, item in meshes.items():
        e = nodes[key].extras
        if (
            item.structure != table[key]
            or e["key"] != key
            or e["partial"] != item.touches_scan_edge
            or e["state"] == State.NOT_RELIABLE.value
            or Tier(e["tier"]) not in (Tier.A, Tier.B)
        ):
            raise ValueError("Contradictory provenance " + key)
        references[key] = item.display
        info[key] = {
            "state": State(e["state"]).value,
            "tier": e["tier"],
            "partial": e["partial"],
            "facts": e.get("mesh", {}),
            "error_mm": match_mesh(item.display, nodes[key]),
        }
    meta = {
        "sha256": {
            name: sha256_file(run / name)
            for name in (
                "mesh/meshes.json",
                "model.glb",
                "run.json",
                "segment/provenance.json",
                "segment/structures.json",
                "segment/labels.nii.gz",
            )
        },
        "source": primary["images"]["volume_sha256"],
        "states": record["states"],
        "gates": [
            {"number": x["gate"], "ran": x["ran"], "name": x["name"]} for x in primary["gates"]
        ],
        "parts": info,
    }
    return references, table, meta


def label(key, st, meta, old):
    if key in old:
        layer, kind, color = [old[key][x] for x in ("layer", "kind", "color")]
    else:
        layer, kind, color = {
            "organ": ("Organs", "organ", [0.80, 0.49, 0.71]),
            "vessel": ("Vessels", "vein", [0.37, 0.63, 0.85]),
            "muscle": ("Muscles", "muscle", [0.89, 0.45, 0.36]),
        }[st.group]
        if key in ("small_bowel", "colon"):
            layer, kind, color = "Bowel", "bowel", [0.85, 0.57, 0.40]
    scope = "Main · " + (
        "Revisar con cuidado"
        if meta["state"] == State.CARE.value
        else "Consistente en el proceso original"
    )
    item = {
        "kind": kind,
        "layer": layer,
        "color": color,
        "label": st.name_es,
        "clipped": meta["partial"],
        "origin": "main",
        "target": True,
        "scope": scope,
        "open": False,
        "tier": meta["tier"],
        "state": meta["state"],
    }
    if kind == "disc":
        item["related"] = old[key]["related"]
    return item


def build(run, previous, out):
    guide = document(previous / "guide.json")
    verified = document(previous / "reopened.json")
    if (
        not verified["intersections"]["passed"]
        or verified["hash"] != sealed(previous / "anatomia.blend")
        or any(sealed(previous / k) != v for k, v in verified["inputs"].items())
    ):
        raise ValueError("Changed review")
    stacks = document(previous / "registration.json")["stacks"]
    base, table, meta = original(run, stacks)
    old = guide["parts"]
    v13 = surfaces(previous / "assembly.npz")
    envelope = surfaces(previous / "envelope.npz")
    if (
        set(v13) != set(old)
        or set(envelope) != {k for k, v in old.items() if v["kind"] == "disc"}
        or not set(envelope) <= base.keys()
    ):
        raise ValueError("Unmatched variants")
    context = context_keys(base, v13)
    primary = {k: label(k, table[k], meta["parts"][k], old) for k in base}
    for k in context:
        primary[k] = dict(
            old[k],
            origin="inferred",
            tier="D",
            state=State.CARE.value,
            scope="V13 · Contexto parcial inferido",
        )
    if any(not set(v["related"]) <= base.keys() for v in primary.values() if v.get("related")):
        raise ValueError("Different level scheme")
    aux = {
        k: dict(
            v,
            origin="experimental",
            scope="V13 · Variante experimental",
            tier="D",
            state=State.CARE.value,
        )
        for k, v in old.items()
        if k not in context
    }
    if any(
        aux[k]["layer"] != primary[k]["layer"] or aux[k]["kind"] != primary[k]["kind"]
        for k in aux.keys() & primary.keys()
    ):
        raise ValueError("Layer mismatch")
    out.mkdir(mode=0o700)
    for name in ("structures.json", "labels.nii.gz"):
        copy_checked(run / "segment" / name, out / name)
    for name in [
        "cards.json",
        "registration.json",
        "volumes.json",
        *[c["file"] for c in document(previous / "cards.json")],
        *[c["file"] for c in document(previous / "volumes.json").values()],
    ]:
        if Path(name).name != name:
            raise ValueError("Invalid image")
        copy_checked(previous / name, out / name)
    # Keep all alternative surfaces independent, even if the keys are identical.
    inputs = {
        "assembly.npz": save(out / "assembly.npz", {**base, **{k: v13[k] for k in context}}),
        "alternate.npz": save(out / "alternate.npz", {k: v13[k] for k in aux}),
        "envelope.npz": copy_checked(previous / "envelope.npz", out / "envelope.npz"),
    }
    meta.update(
        context=context,
        experimental={
            f: sealed(previous / f)
            for f in (
                "assembly.npz",
                "envelope.npz",
                "registration.json",
                "guide.json",
                "reopened.json",
            )
        },
    )
    inputs["lineage.json"] = put(out / "lineage.json", meta)
    put(
        out / "guide.json",
        {
            "parts": primary,
            "alternate": aux,
            "context": context,
            "home": guide["home"],
            "cards": guide["cards"],
            "inputs": inputs,
            "assembly": inputs["assembly.npz"],
            "faint": around_the_spine(
                [{"key": k, "touches_scan_edge": v["clipped"]} for k, v in primary.items()]
            ),
        },
    )
    print(
        "Pipeline",
        len(base),
        "additional context",
        len(context),
        "experimental replacements",
        len(aux),
    )


def states(out):
    g = document(out / "guide.json")
    if any(sealed(out / name) != digest for name, digest in g["inputs"].items()):
        raise ValueError("Changed assembly")
    main = surfaces(out / "assembly.npz")
    review = surfaces(out / "alternate.npz") | {k: main[k] for k in g["context"]}
    return g, [main, review, review | surfaces(out / "envelope.npz")]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("review", type=folder)
    parser.add_argument("output", type=folder)
    args = parser.parse_args()
    build(args.run, args.review, args.output)
