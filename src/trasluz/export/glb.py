"""Binary glTF 2.0 (GLB): one node and one mesh per structure, in metres, +Y up.

The conversion from patient LPS millimetres is trasluz.core.coords and nothing
else. No node carries a transform: positions in the file are final, so a viewer
that ignores transforms cannot misplace a structure.
"""

from __future__ import annotations

import json
import struct
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from trasluz.core.coords import is_mirror, lps_direction_to_gltf, lps_mm_to_gltf_m
from trasluz.core.report import NOTICE_EN, NOTICE_ES
from trasluz.core.structures import State, Structure, Tier
from trasluz.mesh import TriangleMesh, signed_volume_mm3

_MAGIC, _JSON, _BIN = 0x46546C67, 0x4E4F534A, 0x004E4942
_FLOAT, _UINT = 5126, 5125
_ARRAY, _ELEMENTS = 34962, 34963


@dataclass(frozen=True)
class GlbStructure:
    """What goes into one node. ``mesh`` is in LPS mm."""

    structure: Structure
    mesh: TriangleMesh
    tier: Tier
    state: State
    partial: bool = False
    """The structure continues beyond the scan; the mesh ends in a flat cut there."""


@dataclass(frozen=True)
class GlbNode:
    """One structure read back. ``points`` are glTF metres, as stored."""

    name: str
    points: np.ndarray
    triangles: np.ndarray
    normals: np.ndarray
    extras: dict = field(default_factory=dict)


def _assert_no_mirror() -> None:
    linear = (lps_mm_to_gltf_m(np.eye(3)) - lps_mm_to_gltf_m(np.zeros((3, 3)))).T
    if is_mirror(linear):
        raise AssertionError("the LPS to glTF conversion mirrors the patient")


def write_glb(
    items: Sequence[GlbStructure], path: str | Path, *, asset_extras: dict | None = None
) -> list[str]:
    """Write the structures and return the keys that were left out.

    A structure in state ``not_reliable`` is never shown, so it is not written;
    its key is listed in the file under ``asset.extras.not_shown``.
    ``asset_extras`` adds provenance. It must hold no patient identifiers.
    """
    _assert_no_mirror()
    shown = [i for i in items if i.state is not State.NOT_RELIABLE]
    left_out = [i.structure.key for i in items if i.state is State.NOT_RELIABLE]
    if not shown:
        raise ValueError("no structure can be shown, so there is nothing to export")
    keys = [i.structure.key for i in shown]
    if len(set(keys)) != len(keys):
        raise ValueError("two structures share a key")

    doc: dict = {
        "asset": {
            "version": "2.0",
            "generator": "trasluz",
            "extras": {
                **(asset_extras or {}),
                "frame": "patient left = +X, superior = +Y, anterior = +Z, metres",
                "notice_en": NOTICE_EN,
                "notice_es": NOTICE_ES,
                "not_shown": left_out,
            },
        },
        "scene": 0,
        "scenes": [{"nodes": list(range(len(shown)))}],
        "nodes": [],
        "meshes": [],
        "materials": [],
        "accessors": [],
        "bufferViews": [],
    }
    binary = bytearray()
    for n, item in enumerate(shown):
        s = item.structure
        points = lps_mm_to_gltf_m(item.mesh.points).astype("<f4")
        placed = TriangleMesh(points.astype(np.float64), item.mesh.triangles)
        if signed_volume_mm3(placed) <= 0:
            raise ValueError(f"{s.key}: the surface faces inwards, encloses nothing or is mirrored")
        normals = lps_direction_to_gltf(item.mesh.point_normals()).astype("<f4")
        position = _add(doc, binary, points, "VEC3", _FLOAT, _ARRAY, bounds=True)
        normal = _add(doc, binary, normals, "VEC3", _FLOAT, _ARRAY)
        indices = item.mesh.triangles.astype("<u4").reshape(-1, 1)
        index = _add(doc, binary, indices, "SCALAR", _UINT, _ELEMENTS)
        doc["materials"].append(_material(s))
        primitive = {
            "attributes": {"POSITION": position, "NORMAL": normal},
            "indices": index,
            "material": n,
            "mode": 4,
        }
        doc["meshes"].append({"name": s.key, "primitives": [primitive]})
        doc["nodes"].append({"name": s.key, "mesh": n, "extras": _extras(item)})
    doc["buffers"] = [{"byteLength": len(binary)}]
    Path(path).write_bytes(_container(doc, bytes(binary)))
    return left_out


def _extras(item: GlbStructure) -> dict:
    s = item.structure
    return {
        "key": s.key,
        "snomed_code": s.snomed_code,
        "tier": item.tier.value,
        "state": item.state.value,
        "partial": item.partial,
        "clinical_name": s.clinical_name,
        "name_en": s.name_en,
        "name_es": s.name_es,
        "side": s.side,
        "group": s.group,
        "model": s.model,
    }


def _material(s: Structure) -> dict:
    # Colours in the table are sRGB; glTF base colour factors are linear.
    c = np.array(s.colour) / 255.0
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return {
        "name": s.key,
        "pbrMetallicRoughness": {
            "baseColorFactor": [*(round(float(v), 6) for v in linear), 1.0],
            "metallicFactor": 0.0,
            "roughnessFactor": 0.8,
        },
    }


def _add(doc, binary, array, kind, component, target, bounds=False) -> int:
    """Append an array to the buffer. All components are 4 bytes, so offsets stay aligned."""
    raw = np.ascontiguousarray(array).tobytes()
    doc["bufferViews"].append(
        {"buffer": 0, "byteOffset": len(binary), "byteLength": len(raw), "target": target}
    )
    binary.extend(raw)
    accessor = {
        "bufferView": len(doc["bufferViews"]) - 1,
        "componentType": component,
        "count": len(array),
        "type": kind,
    }
    if bounds:
        accessor["min"] = [float(v) for v in array.min(axis=0)]
        accessor["max"] = [float(v) for v in array.max(axis=0)]
    doc["accessors"].append(accessor)
    return len(doc["accessors"]) - 1


def _container(doc: dict, binary: bytes) -> bytes:
    text = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    text += b" " * (-len(text) % 4)
    binary += b"\0" * (-len(binary) % 4)
    body = struct.pack("<II", len(text), _JSON) + text
    body += struct.pack("<II", len(binary), _BIN) + binary
    return struct.pack("<III", _MAGIC, 2, 12 + len(body)) + body


def read_glb(path: str | Path) -> tuple[dict[str, GlbNode], dict]:
    """Read a file written by :func:`write_glb`: nodes by name, and ``asset.extras``.

    Not a general glTF reader. It refuses node transforms rather than ignore them.
    """
    raw = Path(path).read_bytes()
    magic, version, length = struct.unpack_from("<III", raw)
    if magic != _MAGIC or version != 2 or length != len(raw):
        raise ValueError(f"{path}: not a complete glTF 2.0 binary file")
    size, kind = struct.unpack_from("<II", raw, 12)
    if kind != _JSON:
        raise ValueError(f"{path}: the first chunk is not JSON")
    doc = json.loads(raw[20 : 20 + size])
    _, kind = struct.unpack_from("<II", raw, 20 + size)
    if kind != _BIN:
        raise ValueError(f"{path}: the second chunk is not binary data")
    start = 28 + size

    def array(index: int) -> np.ndarray:
        a = doc["accessors"][index]
        view = doc["bufferViews"][a["bufferView"]]
        width = {"VEC3": 3, "SCALAR": 1}[a["type"]]
        dtype = {_FLOAT: "<f4", _UINT: "<u4"}[a["componentType"]]
        data = np.frombuffer(raw, dtype, a["count"] * width, start + view["byteOffset"])
        return data.reshape(-1, width)

    nodes = {}
    for node in doc["nodes"]:
        if {"matrix", "rotation", "scale", "translation", "children"} & node.keys():
            raise ValueError(f"{path}: node {node['name']} carries a transform or children")
        primitive = doc["meshes"][node["mesh"]]["primitives"][0]
        nodes[node["name"]] = GlbNode(
            name=node["name"],
            points=array(primitive["attributes"]["POSITION"]).astype(np.float64),
            triangles=array(primitive["indices"]).reshape(-1, 3).astype(np.int64),
            normals=array(primitive["attributes"]["NORMAL"]).astype(np.float64),
            extras=node.get("extras", {}),
        )
    return nodes, doc["asset"].get("extras", {})
