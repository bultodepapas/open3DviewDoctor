"""Binary glTF 2.0 (GLB): one node and one mesh per structure, in metres, +Y up.

The conversion from patient LPS millimetres is trasluz.core.coords and nothing
else. In the default form no node carries a transform: positions in the file are
final, so a viewer that ignores transforms cannot misplace a structure.

The quantized form (``grid`` given) stores positions as 16-bit steps on one grid
for all structures, and normals as 8-bit values: 12 bytes per point instead of 24.
It needs the glTF extension KHR_mesh_quantization, which three.js reads without an
extra decoder. Every node then carries the same translation and the same uniform
positive scale, which take steps to metres. Because the grid is shared, a point
that two structures share is still the same point in the file.
"""

from __future__ import annotations

import json
import struct
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from trasluz.core.coords import is_mirror, lps_direction_to_gltf, lps_mm_to_gltf_m
from trasluz.core.report import NOTICE_EN, NOTICE_ES
from trasluz.core.structures import State, Structure, Tier
from trasluz.mesh import TriangleMesh, signed_volume_mm3

_MAGIC, _JSON, _BIN = 0x46546C67, 0x4E4F534A, 0x004E4942
_FLOAT, _UINT, _USHORT, _BYTE = 5126, 5125, 5123, 5120
_DTYPES = {_FLOAT: "<f4", _UINT: "<u4", _USHORT: "<u2", _BYTE: "i1"}
_QUANTIZATION = "KHR_mesh_quantization"
_STEPS = 65535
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
    normals: np.ndarray | None = None
    """Unit normals in LPS, one per point. None: computed from the mesh."""
    mesh_facts: dict | None = None
    """How this mesh differs from the voxel boundary, copied into ``extras.mesh``."""


@dataclass(frozen=True)
class QuantizationGrid:
    """``origin_m`` and ``step_m`` take 16-bit steps to glTF metres."""

    origin_m: tuple[float, float, float]
    step_m: float

    @classmethod
    def around(cls, meshes: Iterable[TriangleMesh]) -> QuantizationGrid:
        """The finest grid that holds all meshes. Use one grid for files shown together."""
        points = [lps_mm_to_gltf_m(m.points) for m in meshes]
        low = np.min([p.min(axis=0) for p in points], axis=0)
        high = np.max([p.max(axis=0) for p in points], axis=0)
        return cls(tuple(float(v) for v in low), float((high - low).max()) / _STEPS)

    def steps(self, points_m: np.ndarray) -> np.ndarray:
        steps = np.rint((points_m - self.origin_m) / self.step_m)
        if steps.min() < 0 or steps.max() > _STEPS:
            raise ValueError("a mesh reaches beyond the quantization grid")
        return steps.astype("<u2")

    def metres(self, steps: np.ndarray) -> np.ndarray:
        return np.asarray(self.origin_m) + steps.astype(np.float64) * self.step_m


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
    items: Sequence[GlbStructure],
    path: str | Path,
    *,
    asset_extras: dict | None = None,
    grid: QuantizationGrid | None = None,
) -> list[str]:
    """Write the structures and return the keys that were left out.

    A structure in state ``not_reliable`` is never shown, so it is not written;
    its key is listed in the file under ``asset.extras.not_shown``.
    ``asset_extras`` adds provenance. It must hold no patient identifiers. With
    ``grid`` the file is quantized, see the module text.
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
    transform = {}
    if grid is not None:
        doc["extensionsUsed"] = doc["extensionsRequired"] = [_QUANTIZATION]
        doc["asset"]["extras"]["position_step_mm"] = grid.step_m * 1000
        transform = {"translation": list(grid.origin_m), "scale": [grid.step_m] * 3}
    binary = bytearray()
    for n, item in enumerate(shown):
        s = item.structure
        metres = lps_mm_to_gltf_m(item.mesh.points)
        points = metres.astype("<f4") if grid is None else grid.steps(metres)
        stored = points if grid is None else grid.metres(points)
        placed = TriangleMesh(stored.astype(np.float64), item.mesh.triangles)
        if signed_volume_mm3(placed) <= 0:
            raise ValueError(f"{s.key}: the surface faces inwards, encloses nothing or is mirrored")
        normals = item.mesh.point_normals() if item.normals is None else item.normals
        if normals.shape != item.mesh.points.shape:
            raise ValueError(f"{s.key}: there must be one normal per point")
        normals = lps_direction_to_gltf(normals)
        indices = item.mesh.triangles.reshape(-1, 1)
        if grid is None:
            position = _add(doc, binary, points, _FLOAT, bounds=True)
            normal = _add(doc, binary, normals.astype("<f4"), _FLOAT)
            index = _add(doc, binary, indices.astype("<u4"), _UINT, elements=True)
        else:
            position = _add(doc, binary, points, _USHORT, bounds=True)
            normal = _add(doc, binary, np.rint(normals * 127).astype("i1"), _BYTE)
            # 65535 itself is reserved by glTF.
            short = len(points) <= _STEPS
            index = _add(
                doc,
                binary,
                indices.astype("<u2" if short else "<u4"),
                _USHORT if short else _UINT,
                elements=True,
            )
        doc["materials"].append(_material(s))
        primitive = {
            "attributes": {"POSITION": position, "NORMAL": normal},
            "indices": index,
            "material": n,
            "mode": 4,
        }
        doc["meshes"].append({"name": s.key, "primitives": [primitive]})
        doc["nodes"].append({"name": s.key, "mesh": n, **transform, "extras": _extras(item)})
    doc["buffers"] = [{"byteLength": len(binary)}]
    Path(path).write_bytes(_container(doc, bytes(binary)))
    return left_out


def _extras(item: GlbStructure) -> dict:
    s = item.structure
    facts = {} if item.mesh_facts is None else {"mesh": item.mesh_facts}
    return {
        **facts,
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


def _add(doc, binary, array, component, *, bounds=False, elements=False) -> int:
    """Append an array to the buffer. Points and buffer views start at multiples of 4 bytes."""
    raw = array
    view = {"buffer": 0, "byteOffset": len(binary), "target": _ELEMENTS if elements else _ARRAY}
    if not elements and array.dtype.itemsize < 4:
        raw = np.zeros((len(array), 4), dtype=array.dtype)
        raw[:, :3] = array
        view["byteStride"] = 4 * array.dtype.itemsize
    data = np.ascontiguousarray(raw).tobytes()
    view["byteLength"] = len(data)
    doc["bufferViews"].append(view)
    binary.extend(data + b"\0" * (-len(data) % 4))
    accessor = {
        "bufferView": len(doc["bufferViews"]) - 1,
        "componentType": component,
        "count": len(array),
        "type": "SCALAR" if elements else "VEC3",
    }
    if component == _BYTE:
        accessor["normalized"] = True
    if bounds:
        accessor["min"] = [v.item() for v in array.min(axis=0)]
        accessor["max"] = [v.item() for v in array.max(axis=0)]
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

    Not a general glTF reader. The only node transform it accepts is the one
    :func:`write_glb` writes for a quantized file; it refuses others rather than ignore them.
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
        dtype = np.dtype(_DTYPES[a["componentType"]])
        stride = view.get("byteStride", width * dtype.itemsize) // dtype.itemsize
        data = np.frombuffer(raw, dtype, a["count"] * stride, start + view["byteOffset"])
        data = data.reshape(-1, stride)[:, :width]
        return data / 127 if a.get("normalized") else data

    quantized = _QUANTIZATION in doc.get("extensionsRequired", [])
    unexpected = {"matrix", "rotation", "children"}
    if not quantized:
        unexpected |= {"scale", "translation"}
    nodes = {}
    for node in doc["nodes"]:
        if unexpected & node.keys():
            raise ValueError(f"{path}: node {node['name']} carries a transform or children")
        primitive = doc["meshes"][node["mesh"]]["primitives"][0]
        points = array(primitive["attributes"]["POSITION"])
        if quantized:
            scale = node["scale"]
            if scale[0] <= 0 or scale != [scale[0]] * 3:
                raise ValueError(f"{path}: node {node['name']} is mirrored or stretched")
            points = QuantizationGrid(tuple(node["translation"]), scale[0]).metres(points)
        nodes[node["name"]] = GlbNode(
            name=node["name"],
            points=points.astype(np.float64),
            triangles=array(primitive["indices"]).reshape(-1, 3).astype(np.int64),
            normals=array(primitive["attributes"]["NORMAL"]).astype(np.float64),
            extras=node.get("extras", {}),
        )
    return nodes, doc["asset"].get("extras", {})
