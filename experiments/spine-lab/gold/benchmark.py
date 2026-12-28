"""Compare two verified project GLBs in patient LPS mm without fitting either one.

Both source hashes must come from verified manifests binding the respective GLB
to its source volume. A GLB sidecar alone cannot establish that relationship.
The key list fixes the scope before comparison. Agreement describes geometry
relative to a research model and provides no evidence of clinical accuracy.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
from pathlib import Path
from statistics import fmean

import numpy as np

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import HashMismatch, sidecar_path, verify_sidecar, write_sidecar
from trasluz.export import GlbNode, read_glb
from trasluz.mesh import TriangleMesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v6 import distances

# V15 evaluate.KEYS. Body illustrations do not correspond to whole vertebrae.
ALIASES = {
    "disc_1": "intervertebral_disc_T12_L1",
    "disc_2": "intervertebral_disc_L1_L2",
    "disc_3": "intervertebral_disc_L2_L3",
    "disc_4": "intervertebral_disc_L3_L4",
    "disc_5": "intervertebral_disc_L4_L5",
    "disc_6": "intervertebral_disc_L5_S1",
}
FRAME = "patient left = +X, superior = +Y, anterior = +Z, metres"
TOLERANCE_MM = 1.0
STEP_MM = 1.0
FORWARD = "reference_to_candidate"
REVERSE = "candidate_to_reference"


def _canonical(key: str) -> str:
    if not isinstance(key, str) or not key or key.strip() != key:
        raise ValueError("Expected a nonempty part name")
    return ALIASES.get(key, key)


def _check_inventory(path: Path, nodes: dict[str, GlbNode]) -> None:
    # read_glb returns a dictionary and only the first primitive. Reject a file
    # whose visible inventory would be silently collapsed by those operations.
    with path.open("rb") as f:
        size = struct.unpack_from("<I", f.read(20), 12)[0]
        doc = json.loads(f.read(size))
    count = len(nodes)
    if (
        not count
        or doc["asset"]["version"] != "2.0"
        or len(doc["nodes"]) != count
        or len(doc["meshes"]) != count
        or sorted(doc["scenes"][doc["scene"]]["nodes"]) != list(range(count))
        or doc.get("animations")
    ):
        raise ValueError("Expected a unique, static GLB inventory")
    for i, node in enumerate(doc["nodes"]):
        mesh = doc["meshes"][i]
        primitives = mesh["primitives"]
        if (
            node["mesh"] != i
            or mesh["name"] != node["name"]
            or len(primitives) != 1
            or primitives[0].get("mode", 4) != 4
            or "targets" in primitives[0]
            or "skin" in node
        ):
            raise ValueError("Expected one named triangle mesh per project node")


def _check_source(meta: dict, source: str) -> None:
    for field in ("source_sha256", "input_sha256", "volume_sha256"):
        if meta.get(field, source) != source:
            raise ValueError("Conflicting source metadata")


def _inventory(path: Path, source: str) -> dict[str, GlbNode]:
    nodes, asset = read_glb(path)
    _check_inventory(path, nodes)
    if not isinstance(asset, dict) or asset.get("frame") != FRAME:
        raise ValueError("Unverified coordinate frame")
    _check_source(asset, source)
    if asset.get("source", source) != source:
        raise ValueError("Conflicting source metadata")
    omitted = set(map(_canonical, asset.get("not_shown", [])))
    result = {}
    for name, node in nodes.items():
        key = _canonical(name)
        if (
            key in result
            or key in omitted
            or not isinstance(node.extras, dict)
            or node.extras.get("key") != name
        ):
            raise ValueError("Ambiguous or inconsistent GLB part names")
        _check_source(node.extras, source)
        if (
            node.normals.shape != node.points.shape
            or not np.isfinite(node.normals).all()
            or not np.isfinite(node.points).all()
            or not len(node.triangles)
            or node.triangles.min() < 0
            or node.triangles.max() >= len(node.points)
            or not isinstance(node.extras.get("partial", False), bool)
        ):
            raise ValueError("Invalid GLB node")
        result[key] = node
    return result


def _part(reference: GlbNode, candidate: GlbNode) -> dict:
    def mesh(node):
        return TriangleMesh(gltf_m_to_lps_mm(node.points), node.triangles)

    partial = reference.extras.get("partial", False) or candidate.extras.get("partial", False)
    scores, _ = distances.compare(mesh(reference), mesh(candidate), STEP_MM, partial=partial)
    a, b = scores["old_to_new"], scores["new_to_old"]
    tol = f"{TOLERANCE_MM:g}"

    def directed(d):
        return {
            "mean_mm": d["mean_mm"],
            "p95_mm": d["p95_mm"],
            "within_fraction": d["coverage"][tol],
        }

    return {
        "reference_key": reference.name,
        "candidate_key": candidate.name,
        "partial_warning": scores["partial_warning"],
        FORWARD: directed(a),
        REVERSE: directed(b),
        "assd_mm": sum(d["mean_mm"] * d["area_mm2"] for d in (a, b))
        / (a["area_mm2"] + b["area_mm2"]),
        "hd95_mm": scores["hd95_mm"],
        "within_fraction": scores["surface_dice"][tol],
        "sampled_max_mm": scores["max_mm"],
    }


def _aggregate(rows) -> dict:
    """Each requested key has one equal vote, including for the mean of part HD95s."""
    means = {
        key: fmean(row[key] for row in rows) for key in ("assd_mm", "hd95_mm", "within_fraction")
    }
    for direction in (FORWARD, REVERSE):
        means[direction] = {
            key: fmean(row[direction][key] for row in rows)
            for key in ("mean_mm", "p95_mm", "within_fraction")
        }
    return means


def compare(reference: Path, candidate: Path, keys: Path, source: str, candidate_source: str):
    """Read sealed inputs. Missing candidates have no scores and prevent aggregation."""
    if not re.fullmatch("[0-9a-f]{64}", source) or source != candidate_source:
        raise ValueError("Require matching SHA-256 digests of the source volume")
    hashes = {
        "reference_sha256": verify_sidecar(reference),
        "candidate_sha256": verify_sidecar(candidate),
        "keys_sha256": verify_sidecar(keys),
    }
    scope = json.loads(keys.read_bytes())
    if not isinstance(scope, list) or not scope or len(set(map(_canonical, scope))) != len(scope):
        raise ValueError("Require a nonempty list of distinct parts")
    refs = _inventory(reference, source)
    candidates = _inventory(candidate, source)
    if not set(map(_canonical, scope)) <= refs.keys():
        raise ValueError("Reference lacks a requested part")
    parts, missing = {}, []
    for name in scope:
        key = _canonical(name)
        if key in candidates:
            parts[name] = _part(refs[key], candidates[key])
        else:
            missing.append(name)
    return {
        **hashes,
        "source_sha256": source,
        "frame": "patient LPS mm",
        "alignment": "none",
        "method": "Area-weighted point-to-triangle distances in both directions",
        "summary": "Pooled area for ASSD and coverage, larger directed p95, equal mean over parts",
        "use": "Geometric agreement with a research model only",
        "max_sample_edge_mm": STEP_MM,
        "tolerance_mm": TOLERANCE_MM,
        "rounding_mm": distances.ROUNDING_MM,
        "expected": len(scope),
        "matched": len(parts),
        "missing": missing,
        "parts": parts,
        "aggregate": None if missing else _aggregate(parts.values()),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "candidate", "keys", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--source", required=True)
    parser.add_argument("--candidate-source", required=True)
    args = parser.parse_args(argv)
    try:
        report = compare(
            args.reference, args.candidate, args.keys, args.source, args.candidate_source
        )
        side = sidecar_path(args.out)
        if side.exists() or side.is_symlink():
            raise FileExistsError
        text = json.dumps(report, indent=2, allow_nan=False) + "\n"
        with args.out.open("x", encoding="utf-8") as f:
            f.write(text)
        write_sidecar(args.out)
    except (OSError, HashMismatch, ValueError, TypeError, IndexError, KeyError, struct.error):
        parser.error("Check source binding, input files, scope and unused output path")


if __name__ == "__main__":
    os.umask(0o077)
    main()
