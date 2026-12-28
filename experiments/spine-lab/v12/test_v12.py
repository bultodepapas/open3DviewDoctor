"""Synthetic checks. No study data are needed."""

import json
import struct
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from export12 import append_sheets
from stage12 import document, folder, put, sealed, stack_atlas
from web12 import paths

from trasluz.core.hashing import write_sidecar
from trasluz.core.structures import State, Structure, Tier
from trasluz.export import GlbStructure, read_glb, write_glb
from trasluz.mesh.surface import TriangleMesh
from trasluz.simulate.section import Plane


def sheet():
    return TriangleMesh(
        np.array([[0, 2, -1], [2, 2, -1], [2, 2, 1], [0, 2, 1]], float),
        np.array([[0, 1, 2], [0, 2, 3]], np.int32),
    )


def test_open_intersection_is_a_path():
    p = Plane(np.zeros((5, 6)), np.eye(4), 1)
    (line,) = paths(sheet(), p)
    assert len(line) == 3
    assert np.allclose(line[:, 1], 2)
    assert np.allclose(sorted(line[:, 0]), [0, 1, 2])
    mat = np.eye(4)
    mat[2, 3] = 5
    assert not paths(sheet(), Plane(p.image, mat, 1))


def planes(root, error=None):
    rows = []
    for i in (2, 0, 1):
        if i == 1 and error == "missing":
            continue
        path = root / f"card{i}.png"
        mat = np.diag([0.5, 0.7, 4.0, 1])
        mat[2, 3] = 4.0 * i
        if error == "offset" and i == 2:
            mat[1, 3] = 1
        Image.fromarray(np.uint8(np.arange(15).reshape(3, 5) + 16 * i)).save(path)
        write_sidecar(path)
        rows.append(
            {
                "series": "demo",
                "file": path.name,
                "accepted": error != "unlinked",
                "slice": i + 1,
                "size": [5, 3],
                "matrix": mat.tolist(),
            }
        )
    put(root / "cards.json", rows)
    put(
        root / "registration.json",
        {"stacks": {"demo": {"accepted": error != "unlinked", "planes": 3, "thickness": 3}}},
    )


def test_atlas_order_and_empty_tile(tmp_path):
    planes(tmp_path)
    stack_atlas(tmp_path, ["demo"])
    doc = document(tmp_path / "volumes.json")["demo"]
    assert doc["fraction"] == 0.75
    assert doc["size"] == [5, 3, 3]
    p = tmp_path / doc["file"]
    assert doc["hash"] == sealed(p)
    with Image.open(p) as atlas:
        assert atlas.size == (10, 6)
        assert np.asarray(atlas)[::3, ::5].tolist() == [[0, 16], [32, 0]]


@pytest.mark.parametrize("error", ["unlinked", "offset", "missing"])
def test_invalid_atlas_rejected(tmp_path, error):
    planes(tmp_path, error)
    with pytest.raises(ValueError):
        stack_atlas(tmp_path, ["demo"])
    assert not (tmp_path / "volumes.json").exists()


@pytest.mark.parametrize("tag", ["..", "", "dir/subdir", "/tmp"])
def test_local_only(tag):
    with pytest.raises(ValueError):
        folder(tag)


def test_sheets_remain_open_in_glb(tmp_path):
    def item(key, mesh, label):
        spec = Structure(
            label=label,
            key=key,
            clinical_name=key,
            name_en=key,
            name_es=key,
            side=None,
            group="demo",
            colour=(200, 130, 112),
            model="synthetic",
        )
        return GlbStructure(spec, mesh, Tier.C, State.CARE, partial=True)

    solid = TriangleMesh(
        np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float),
        np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]),
    )
    original = tmp_path / "one.glb"
    write_glb([item("solid", solid, 1)], original)
    raw = append_sheets(original.read_bytes(), [item("surface", sheet(), 2)])
    dest = tmp_path / "both.glb"
    dest.write_bytes(raw)
    doc = json.loads(raw[20 : 20 + struct.unpack_from("<I", raw, 12)[0]])
    assert doc["materials"][-1]["doubleSided"] is True
    meshes, _ = read_glb(dest)
    assert set(meshes) == {"surface", "solid"}
    assert np.array_equal(meshes["surface"].triangles, sheet().triangles)
