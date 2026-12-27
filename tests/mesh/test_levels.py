"""Levels of detail: bounds, closed surfaces, and boundaries that neighbours share."""

import numpy as np
import pytest
from terraces import MODEL_MM, terraced

from trasluz import phantoms as ph
from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import (
    DisplayParameters,
    build_levels,
    build_meshes,
    load_mesh_set,
    mesh_stats,
    save_mesh_set,
)
from trasluz.verify.roundtrip import check_roundtrip, distance_to_surface, surface_samples

MODEL = DisplayParameters(model_resolution_mm=MODEL_MM)
BOUNDS = (0.5, 1.5)


def _many_labels(data: np.ndarray) -> tuple[Volume, StructureTable]:
    base = ph.sphere(3).table.structures[0]
    table = StructureTable(
        structures=[
            base.model_copy(update={"label": int(n), "key": f"s{n}"}) for n in np.unique(data) if n
        ]
    )
    return Volume(data=data, affine=ph.make_grid(data.shape, (1, 1, 1))), table


@pytest.mark.parametrize(
    "make, options",
    [
        (ph.sphere, {}),
        (ph.cube, {"axes": ph.rotation_xyz(20, -15, 30)}),
        (ph.nested_shells, {}),
        (ph.chiral_block, {}),
        (ph.thin_plates, {"thicknesses": [1.5, 3.0, 6.0]}),
        (ph.tubes, {"diameters": [3.0, 6.0], "axis": (0, 1, 1)}),
    ],
    ids=["sphere", "oblique_cube", "shells", "chiral_block", "plates", "tubes"],
)
def test_no_level_exceeds_its_bound(make, options):
    fine, labels = terraced(make, **options)
    meshes = build_meshes(labels, fine.table, MODEL)
    levels = build_levels(meshes, BOUNDS)
    assert [level.name for level in levels] == ["lod0", "lod1", "lod2"]
    counts = [level.n_triangles for level in levels]
    assert counts[0] > counts[1] > counts[2]
    for level in levels:
        for key, item in level.meshes.items():
            full = meshes.meshes[key].display
            # Sampled more densely than the stage itself does.
            there = distance_to_surface(surface_samples(item.mesh, 0.4)[0], full)
            back = distance_to_surface(surface_samples(full, 0.4)[0], item.mesh)
            assert max(there.max(), back.max()) <= level.bound_mm + 0.02
            stats = mesh_stats(item.mesh)
            assert stats.watertight
            volume = mesh_stats(full).signed_volume_mm3
            assert stats.signed_volume_mm3 == pytest.approx(volume, rel=0.0101)
            assert np.allclose(np.linalg.norm(item.normals, axis=1), 1)


def test_a_flat_shape_needs_few_triangles():
    p = ph.cube(30.0)
    levels = build_levels(build_meshes(p.labels, p.table), BOUNDS)
    assert levels[2].n_triangles < levels[0].n_triangles / 50


def test_neighbours_share_every_triangle_of_their_boundary():
    fine, labels = terraced(ph.nested_shells)
    for level in build_levels(build_meshes(labels, fine.table, MODEL), BOUNDS):

        def corners(key, meshes=level.meshes):
            mesh = meshes[key].mesh
            return {frozenset(map(tuple, mesh.points[t])) for t in mesh.triangles}

        inner = corners("core")
        assert inner <= corners("shell_1")  # so the gap between them is exactly zero
        assert corners("shell_1") & corners("shell_2")


@pytest.mark.parametrize("seed", range(4))
def test_blocks_that_touch_in_every_way_stay_closed(seed):
    # Blocks of 3 voxels with random labels and random holes: edges with four sheets,
    # points where two parts of a structure meet, tunnels, single voxels.
    rng = np.random.default_rng(seed)
    data = np.kron(rng.integers(0, 5, (7, 7, 7)), np.ones((3, 3, 3), int)).astype(np.int16)
    data[rng.random(data.shape) < 0.05] = 0
    meshes = build_meshes(*_many_labels(data))
    for level in build_levels(meshes, BOUNDS):
        for key, item in level.meshes.items():
            assert mesh_stats(item.mesh).watertight, (level.name, key)
            assert item.max_from_display_mm <= level.bound_mm


def test_coarse_levels_pass_gate_5():
    fine, labels = terraced(ph.chiral_block)
    meshes = build_meshes(labels, fine.table, MODEL)
    for level in build_levels(meshes, BOUNDS):
        for key, item in level.meshes.items():
            label = meshes.meshes[key].structure.label
            r = check_roundtrip(item.mesh, labels, label, key, model_resolution_mm=MODEL_MM)
            assert r.passed, (level.name, [g for g in r.gates if g.stops_pipeline])


def test_two_runs_give_identical_levels():
    fine, labels = terraced(ph.nested_shells)
    meshes = build_meshes(labels, fine.table, MODEL)
    first, second = (build_levels(meshes, BOUNDS)[-1].meshes for _ in range(2))
    for key in first:
        assert np.array_equal(first[key].mesh.points, second[key].mesh.points)
        assert np.array_equal(first[key].mesh.triangles, second[key].mesh.triangles)


def test_wrong_requests_are_refused(tmp_path):
    p = ph.sphere(5)
    meshes = build_meshes(p.labels, p.table)
    for bounds in ((1.0, 0.5), (0.0,)):
        with pytest.raises(ValueError, match="bounds"):
            build_levels(meshes, bounds)
    save_mesh_set(meshes, tmp_path)
    with pytest.raises(ValueError, match="from disk"):
        build_levels(load_mesh_set(tmp_path), BOUNDS)
