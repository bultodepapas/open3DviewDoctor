"""Levels on disk: quantized files, their index, and the right way round at every level."""

import json

import numpy as np
import pytest

from trasluz import phantoms as ph
from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import sha256_file
from trasluz.core.structures import State, Tier
from trasluz.export import (
    GlbStructure,
    LevelIndex,
    MeshError,
    QuantizationGrid,
    read_glb,
    write_glb,
    write_levels,
)
from trasluz.mesh import build_levels, build_meshes, signed_volume_mm3
from trasluz.mesh.surface import TriangleMesh

CENTRE = (-31.0, 12.5, 200.25)
GRIDS = {
    "isotropic": {"spacing": (1.0, 1.0, 1.0)},
    "oblique": {"spacing": (0.8, 0.8, 1.5), "direction": ph.rotation_xyz(20, -15, 30)},
    "negative_determinant": {"spacing": (0.8, 0.8, 1.5), "reversed_axes": (0,)},
}


def _write(folder, p, states=None, groups=None):
    meshes = build_meshes(p.labels, p.table)
    levels = build_levels(meshes, (0.4, 1.2))
    items = [
        GlbStructure(
            m.structure.model_copy(update={"group": (groups or {}).get(key, "phantom")}),
            m.display,
            Tier.A,
            (states or {}).get(key, State.CONSISTENT),
        )
        for key, m in meshes.meshes.items()
    ]
    errors = {
        level.name: {k: MeshError(mean_mm=0.1, p95_mm=0.2, max_mm=0.3) for k in level.meshes}
        for level in levels
    }
    index = write_levels(levels, items, folder, errors=errors, smoothing_bound_mm=0.5)
    return levels, index


@pytest.mark.parametrize("grid", GRIDS.values(), ids=GRIDS.keys())
def test_every_level_reads_back_the_right_way_round(tmp_path, grid):
    p = ph.chiral_block(centre=CENTRE, **grid)
    levels, index = _write(tmp_path, p)
    assert index == LevelIndex.model_validate_json((tmp_path / "levels.json").read_text())
    half_step = index.position_step_mm / 2 * np.sqrt(3) + 1e-9
    assert half_step < 0.01
    x, y, z = np.array(CENTRE) / 1000
    centre = np.array([x, z, -y])  # the documented rule, written out by hand
    for level, entry in zip(levels, index.levels, strict=True):
        nodes = {}
        for file in entry.files:
            assert sha256_file(tmp_path / file.file) == file.sha256
            assert (tmp_path / file.file).stat().st_size == file.bytes
            nodes |= read_glb(tmp_path / file.file)[0]
        d = {k: n.points.mean(axis=0) - centre for k, n in nodes.items()}
        assert d["marker_right"][0] < -0.02
        assert d["marker_anterior"][2] > 0.02
        assert d["marker_superior"][1] > 0.02
        for key, node in nodes.items():
            back = gltf_m_to_lps_mm(node.points)
            stored = level.meshes[key].mesh
            assert np.linalg.norm(back - stored.points, axis=1).max() <= half_step
            assert np.array_equal(node.triangles, stored.triangles)
            assert signed_volume_mm3(TriangleMesh(node.points, node.triangles)) > 0
            # Chiral by itself: mirrored, its small box would be more than 5 mm off.
            tolerance = np.linalg.norm(p.labels.spacing) + level.bound_mm
            assert np.abs(p.truth[key].signed_distance(back)).max() <= tolerance


def test_nodes_and_files_say_how_exact_they_are(tmp_path):
    _, index = _write(tmp_path, ph.nested_shells())
    coarse = index.levels[-1]
    assert index.first == coarse.name == "lod2" and [f.file for f in coarse.files] == ["lod2.glb"]
    nodes, extras = read_glb(tmp_path / "lod2.glb")
    assert (extras["level"], extras["level_bound_mm"]) == ("lod2", 1.2)
    assert extras["smoothing_bound_mm"] == 0.5
    for key, node in nodes.items():
        facts = node.extras["mesh"]
        assert facts["from_voxel_boundary"] == {"mean_mm": 0.1, "p95_mm": 0.2, "max_mm": 0.3}
        assert facts["n_triangles"] == len(node.triangles) == coarse.structures[key].n_triangles
        assert facts["max_from_display_mm"] <= 1.2


def test_finer_levels_are_split_by_body_system_and_still_meet(tmp_path):
    groups = {"core": "organ", "shell_1": "organ", "shell_2": "bone/other"}
    _, index = _write(tmp_path, ph.nested_shells(), groups=groups)
    files = {f.group: f.file for f in index.levels[1].files}
    assert files == {"organ": "lod1/organ.glb", "bone/other": "lod1/bone_other.glb"}
    inner = read_glb(tmp_path / files["organ"])[0]["shell_1"].points
    outer = {tuple(q) for q in read_glb(tmp_path / files["bone/other"])[0]["shell_2"].points}
    assert sum(tuple(q) in outer for q in inner) > 50  # the same points, from two files


def test_a_structure_that_is_not_reliable_is_in_no_level(tmp_path):
    _, index = _write(tmp_path, ph.nested_shells(), states={"shell_1": State.NOT_RELIABLE})
    assert index.not_shown == ["shell_1"]
    for entry in index.levels:
        assert "shell_1" not in entry.structures
        for file in entry.files:
            assert "shell_1" not in read_glb(tmp_path / file.file)[0]


def test_quantized_file_follows_the_extension_and_is_smaller(tmp_path):
    p = ph.sphere(20)
    m = build_meshes(p.labels, p.table).meshes["sphere"]
    item = GlbStructure(m.structure, m.display, Tier.A, State.CONSISTENT)
    write_glb([item], tmp_path / "full.glb")
    write_glb([item], tmp_path / "small.glb", grid=QuantizationGrid.around([m.display]))
    full, small = ((tmp_path / f).read_bytes() for f in ("full.glb", "small.glb"))
    assert len(small) < 0.55 * len(full)
    doc = json.loads(small[20 : 20 + int.from_bytes(small[12:16], "little")])
    assert doc["extensionsRequired"] == doc["extensionsUsed"] == ["KHR_mesh_quantization"]
    position, normal, index = doc["accessors"]
    assert (position["componentType"], normal["componentType"]) == (5123, 5120)
    assert normal["normalized"] and index["componentType"] == 5123
    assert max(position["max"]) == 65535 and min(position["min"]) == 0
    assert all(v["byteOffset"] % 4 == 0 for v in doc["bufferViews"])
    a, b = (read_glb(tmp_path / f)[0]["sphere"] for f in ("full.glb", "small.glb"))
    assert np.einsum("ij,ij->i", a.normals, b.normals).min() > 0.98


def test_a_stretched_or_mirrored_node_is_refused(tmp_path):
    p = ph.sphere(5)
    m = build_meshes(p.labels, p.table).meshes["sphere"]
    item = GlbStructure(m.structure, m.display, Tier.A, State.CONSISTENT)
    path = tmp_path / "x.glb"
    write_glb([item], path, grid=QuantizationGrid.around([m.display]))
    raw = path.read_bytes()
    at = raw.index(b'"scale":[') + len(b'"scale":[')
    path.write_bytes(raw[:at] + b"-" + raw[at : at + 3] + raw[at + 4 :])
    with pytest.raises(ValueError, match="mirrored"):
        read_glb(path)
