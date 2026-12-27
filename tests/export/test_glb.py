"""Handedness and metadata from label map to GLB and back."""

import json
import struct

import numpy as np
import pytest

from trasluz import phantoms as ph
from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.structures import State, Tier
from trasluz.export import GlbStructure, read_glb, write_glb
from trasluz.mesh import (
    TriangleMesh,
    build_meshes,
    load_mesh_set,
    mesh_files,
    save_mesh_set,
    signed_volume_mm3,
)

GRIDS = {
    "isotropic": {"spacing": (1.0, 1.0, 1.0)},
    "thick_slices": {"spacing": (0.6, 0.6, 5.0)},
    "oblique": {"spacing": (0.8, 0.8, 1.5), "direction": ph.rotation_xyz(20, -15, 30)},
    "negative_determinant": {"spacing": (0.8, 0.8, 1.5), "reversed_axes": (0,)},
}
CENTRE = (-31.0, 12.5, 200.25)


def _items(meshes, state=State.CONSISTENT):
    return [GlbStructure(m.structure, m.display, Tier.A, state) for m in meshes.values()]


def _markers_ok(points: dict[str, np.ndarray], centre) -> bool:
    """In glTF: right is -X, front is +Z, head is +Y, measured from the block's centre."""
    d = {k: v.mean(axis=0) - centre for k, v in points.items()}
    return bool(
        d["marker_right"][0] < -0.02
        and d["marker_anterior"][2] > 0.02
        and d["marker_superior"][1] > 0.02
    )


@pytest.mark.parametrize("grid", GRIDS.values(), ids=GRIDS.keys())
def test_chiral_block_keeps_its_sides_from_labels_to_glb(tmp_path, grid):
    p = ph.chiral_block(centre=CENTRE, **grid)
    p.save(tmp_path)
    mesh_files(tmp_path / "labels.nii.gz", tmp_path / "structures.json", tmp_path / "m")
    meshes = load_mesh_set(tmp_path / "m").meshes
    write_glb(_items(meshes), tmp_path / "x.glb")
    nodes, _ = read_glb(tmp_path / "x.glb")

    x, y, z = np.array(CENTRE) / 1000
    centre = np.array([x, z, -y])  # the documented rule, written out by hand
    assert _markers_ok({k: n.points for k, n in nodes.items()}, centre)
    diagonal = np.linalg.norm(p.labels.spacing)  # the bound for a display mesh, see tests/mesh
    for key, node in nodes.items():
        back = gltf_m_to_lps_mm(node.points)
        assert np.abs(back - meshes[key].display.points).max() < 1e-3
        assert np.array_equal(node.triangles, meshes[key].display.triangles)
        assert signed_volume_mm3(TriangleMesh(node.points, node.triangles)) > 0
        # The block is chiral by itself: only the right way round does it fit the truth.
        assert np.abs(p.truth[key].signed_distance(back)).max() <= diagonal


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_a_mirrored_array_is_visible_in_the_glb(tmp_path, axis):
    p = ph.chiral_block()
    mirrored = ph.mirror_without_affine(p.labels, axis)
    write_glb(_items(build_meshes(mirrored, p.table).meshes), tmp_path / "x.glb")
    nodes, _ = read_glb(tmp_path / "x.glb")
    assert not _markers_ok({k: n.points for k, n in nodes.items()}, np.zeros(3))
    # Even without the markers: the block's own shape no longer matches.
    back = gltf_m_to_lps_mm(nodes["block"].points)
    assert np.abs(p.truth["block"].signed_distance(back)).max() > 5


def test_no_rotation_hides_the_mirror():
    # Best rigid fit of the four structure centres: exact for the original, not for the mirror.
    p = ph.chiral_block()
    truth = np.array([s.centroid_lps for s in p.truth.values()])

    def misfit(labels):
        found = np.array(
            [labels.index_to_patient(np.argwhere(labels.data == n)).mean(axis=0) for n in (1, 2, 3, 4)]
        )
        a, b = found - found.mean(axis=0), truth - truth.mean(axis=0)
        u, _, vt = np.linalg.svd(a.T @ b)
        keep = np.diag([1, 1, np.sign(np.linalg.det(u @ vt))])
        return np.abs(a @ u @ keep @ vt - b).max()

    assert misfit(p.labels) < 0.5
    assert misfit(ph.mirror_without_affine(p.labels, 0)) > 5


def test_nodes_carry_names_codes_tier_and_state(tmp_path):
    p = ph.nested_shells()
    meshes = build_meshes(p.labels, p.table).meshes
    items = _items(meshes)
    coded = items[0].structure.model_copy(update={"snomed_code": "0", "name_es": "núcleo"})
    items[0] = GlbStructure(coded, items[0].mesh, Tier.B, State.CARE)
    write_glb(items, tmp_path / "x.glb", asset_extras={"pipeline_version": "test"})
    nodes, extras = read_glb(tmp_path / "x.glb")
    assert list(nodes) == ["core", "shell_1", "shell_2"]
    e = nodes["core"].extras
    assert (e["key"], e["snomed_code"], e["tier"], e["state"]) == ("core", "0", "B", "check_with_care")
    assert (e["name_en"], e["name_es"]) == ("core", "núcleo")
    assert extras["pipeline_version"] == "test" and "not a medical device" in extras["notice_en"]


def test_not_reliable_structures_are_left_out_and_listed(tmp_path):
    p = ph.nested_shells()
    items = _items(build_meshes(p.labels, p.table).meshes)
    items[1] = GlbStructure(items[1].structure, items[1].mesh, Tier.A, State.NOT_RELIABLE)
    assert write_glb(items, tmp_path / "x.glb") == ["shell_1"]
    nodes, extras = read_glb(tmp_path / "x.glb")
    assert "shell_1" not in nodes and extras["not_shown"] == ["shell_1"]
    with pytest.raises(ValueError, match="nothing to export"):
        write_glb([items[1]], tmp_path / "y.glb")


def test_inverted_mesh_is_refused(tmp_path):
    p = ph.sphere(5)
    m = build_meshes(p.labels, p.table).meshes["sphere"]
    bad = TriangleMesh(m.reference.points, m.reference.triangles[:, ::-1])
    with pytest.raises(ValueError, match="inwards"):
        write_glb([GlbStructure(m.structure, bad, Tier.A, State.CONSISTENT)], tmp_path / "x.glb")


def test_container_follows_the_specification(tmp_path):
    p = ph.sphere(5)
    save_mesh_set(build_meshes(p.labels, p.table), tmp_path)
    write_glb(_items(load_mesh_set(tmp_path).meshes), tmp_path / "x.glb")
    raw = (tmp_path / "x.glb").read_bytes()
    assert raw[:4] == b"glTF" and struct.unpack_from("<II", raw, 4) == (2, len(raw))
    size = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20 : 20 + size])
    assert size % 4 == 0 and len(raw) % 4 == 0
    node = read_glb(tmp_path / "x.glb")[0]["sphere"]
    position = doc["accessors"][0]
    assert np.allclose(position["min"], node.points.min(axis=0))
    assert np.allclose(position["max"], node.points.max(axis=0))
    assert np.allclose(np.linalg.norm(node.normals, axis=1), 1, atol=1e-5)
    assert all("matrix" not in n and "scale" not in n for n in doc["nodes"])
    # An independent reader sees the same positions.
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkIOGeometry import vtkGLTFReader

    reader = vtkGLTFReader()
    reader.SetFileName(str(tmp_path / "x.glb"))
    reader.Update()
    leaf = reader.GetOutput()
    while leaf.IsA("vtkMultiBlockDataSet"):
        leaf = leaf.GetBlock(0)
    assert np.allclose(vtk_to_numpy(leaf.GetPoints().GetData()), node.points, atol=1e-7)
