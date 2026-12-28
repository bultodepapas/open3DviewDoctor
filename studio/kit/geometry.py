# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads the measured geometry without Blender, so that Blender can be checked against it.

Axes. glTF: +X patient's left, +Y head, +Z front, metres. Blender after import: +X patient's
left, +Z head, -Y front. So (x, y, z) in the file is (x, -z, y) in Blender.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import struct
from dataclasses import dataclass

import numpy as np

_TYPES = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
#: Largest distance, in metres, between a vertex in the file and in Blender. Both are 32-bit
#: floats and a body is under 2 m long, where one rounding step is 0.00012 mm.
TOLERANCE_M = 1e-6


@dataclass(frozen=True)
class Node:
    """One structure as stored in the GLB. ``points`` are in Blender axes, metres."""

    key: str
    extras: dict
    points: np.ndarray
    n_triangles: int
    triangles: np.ndarray


def read_glb(path) -> dict[str, Node]:
    """The nodes of a GLB written by ``trasluz.export``. Not a general glTF reader."""
    with open(path, "rb") as file:
        magic, version, _ = struct.unpack("<4sII", file.read(12))
        length, kind = struct.unpack("<I4s", file.read(8))
        if magic != b"glTF" or version != 2 or kind != b"JSON":
            raise ValueError("not a binary glTF 2.0 file")
        doc = json.loads(file.read(length))
        length, kind = struct.unpack("<I4s", file.read(8))
        if kind != b"BIN\0":
            raise ValueError("the file holds no binary part")
        binary = file.read(length)
    nodes = {}
    for node in doc["nodes"]:
        if "mesh" not in node or set(node) - {"name", "mesh", "extras", "translation", "scale"}:
            raise ValueError(f"unexpected node: {node.get('name')!r}")
        (primitive,) = doc["meshes"][node["mesh"]]["primitives"]
        accessor = doc["accessors"][primitive["attributes"]["POSITION"]]
        view = doc["bufferViews"][accessor["bufferView"]]
        dtype = np.dtype(_TYPES[accessor["componentType"]])
        stride = view.get("byteStride", 3 * dtype.itemsize)
        start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        stored = np.ndarray(
            (accessor["count"], 3), dtype, binary, start, (stride, dtype.itemsize)
        ).astype(np.float64)
        corners = doc["accessors"][primitive["indices"]]
        first = doc["bufferViews"][corners["bufferView"]].get("byteOffset", 0)
        triangles = np.frombuffer(
            binary, _TYPES[corners["componentType"]], corners["count"],
            first + corners.get("byteOffset", 0),
        )  # fmt: skip
        points = stored * node.get("scale", (1, 1, 1)) + node.get("translation", (0, 0, 0))
        if node["name"] in nodes:
            raise ValueError(f"two nodes are called {node['name']!r}")
        nodes[node["name"]] = Node(
            node["name"],
            node.get("extras", {}),
            np.stack([points[:, 0], -points[:, 2], points[:, 1]], axis=1),
            corners["count"] // 3,
            triangles.reshape(-1, 3).astype(np.int64),
        )
    return nodes


def fingerprint(meshes) -> str:
    """SHA-256 over every (name, points, triangles, matrix), sorted by name.

    Any vertex that moves by one bit, any changed triangle and any moved object changes it.
    """
    total = hashlib.sha256()
    for name, points, triangles, matrix in sorted(meshes, key=lambda m: m[0]):
        total.update(name.encode("utf-8") + b"\0")
        for array, dtype in ((points, "<f4"), (triangles, "<i4"), (matrix, "<f4")):
            array = np.ascontiguousarray(array, dtype=dtype)
            total.update(struct.pack("<Q", array.size))
            total.update(array.tobytes())
    return total.hexdigest()


def largest_offset_m(points: np.ndarray, reference: np.ndarray) -> float:
    """Largest distance between two lists of points in the same order; infinite if lengths differ."""
    if points.shape != reference.shape:
        return float("inf")
    return float(np.sqrt(((points - reference) ** 2).sum(axis=1).max())) if len(points) else 0.0


@dataclass(frozen=True)
class Grid:
    """The voxel grid of the label map: where the images end and where each slice lies."""

    shape: tuple[int, int, int]
    index_to_blender: np.ndarray
    """4 x 4: voxel index to Blender metres."""

    @property
    def slice_axis(self) -> int | None:
        """The axis with clearly the largest step. None when no axis stands out."""
        steps = np.linalg.norm(self.index_to_blender[:3, :3], axis=0)
        order = np.argsort(steps)
        return int(order[2]) if steps[order[2]] > 1.2 * steps[order[1]] else None

    def to_index(self, points: np.ndarray) -> np.ndarray:
        back = np.linalg.inv(self.index_to_blender)
        return points @ back[:3, :3].T + back[:3, 3]


def read_grid(path) -> Grid:
    """Size and position of a NIfTI-1 label map, from its header only."""
    with gzip.open(path, "rb") as file:
        header = file.read(348)
    if len(header) < 348 or struct.unpack("<i", header[:4])[0] != 348:
        raise ValueError("not a little-endian NIfTI-1 file")
    dim = struct.unpack("<8h", header[40:56])
    sform_code = struct.unpack("<h", header[254:256])[0]
    if dim[0] != 3 or min(dim[1:4]) < 1 or sform_code < 1:
        raise ValueError("the label map needs three axes and an sform")
    ras_mm = np.vstack([np.frombuffer(header[280:328], "<f4").reshape(3, 4), [0, 0, 0, 1]])
    # NIfTI: +x right, +y front, +z head, mm. Blender: +x left, -y front, +z head, metres.
    to_blender = np.diag([-1e-3, -1e-3, 1e-3, 1.0]) @ ras_mm
    if abs(np.linalg.det(to_blender[:3, :3])) < 1e-15:
        raise ValueError("the label map's grid is flat")
    return Grid(tuple(int(n) for n in dim[1:4]), to_blender)


@dataclass(frozen=True)
class Image:
    """A scan as it was read: values on their own grid, and how to show them in grey."""

    grid: Grid
    values: np.ndarray

    def grey(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Grey from 0 to 1 at these places (Blender metres), and whether the image covers them.

        Straight lines between the pixels of a slice, never between two slices: every value
        shown comes from one image, the one nearest to the place.
        """
        at = self.grid.to_index(points.reshape(-1, 3))
        size = np.array(self.grid.shape)
        covered = ((at > -0.5) & (at < size - 0.5)).all(axis=1)
        at = np.clip(at, 0, size - 1)
        axis = self.grid.slice_axis
        if axis is not None:
            at[:, axis] = np.rint(at[:, axis])
        low = np.minimum(np.floor(at).astype(int), np.maximum(size - 2, 0))
        part = at - low
        total = np.zeros(len(at))
        for corner in range(8):
            step = np.array([corner >> k & 1 for k in range(3)])
            weight = np.prod(np.where(step, part, 1 - part), axis=1)
            where = np.minimum(low + step, size - 1)
            total += weight * self.values[where[:, 0], where[:, 1], where[:, 2]]
        dark, bright = np.percentile(self.values[self.values > 0], (1.0, 99.3))
        grey = np.clip((total - dark) / max(bright - dark, 1e-9), 0.0, 1.0)
        return grey.reshape(points.shape[:-1]), covered.reshape(points.shape[:-1])


_NIFTI = {2: "<u1", 4: "<i2", 8: "<i4", 16: "<f4", 64: "<f8", 256: "<i1", 512: "<u2", 768: "<u4"}


def read_image(path) -> Image:
    """A NIfTI-1 image written by the pipeline."""
    grid = read_grid(path)
    with gzip.open(path, "rb") as file:
        raw = file.read()
    kind = struct.unpack("<h", raw[70:72])[0]
    start = int(struct.unpack("<f", raw[108:112])[0])
    if kind not in _NIFTI:
        raise ValueError(f"unknown kind of number in the image: {kind}")
    count = int(np.prod(grid.shape))
    values = np.frombuffer(raw, _NIFTI[kind], count, start).reshape(grid.shape, order="F")
    return Image(grid, values.astype(np.float32))
