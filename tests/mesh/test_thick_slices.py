"""Display meshes from label maps with slices filled in between thick ones.

Truth is the phantom's analytic surface. The reference mesh, the volumes and gate 5
stay on the measured label map.
"""

import numpy as np
import pytest

from trasluz import phantoms as ph
from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import (
    build_levels,
    build_meshes,
    load_mesh_set,
    mesh_stats,
    save_mesh_set,
)
from trasluz.mesh.distance import surface_samples
from trasluz.prepare import interpolate_labels
from trasluz.verify.roundtrip import check_roundtrip, revoxelise

THICK = (0.6, 0.6, 5.0)
SHIFTS = np.random.default_rng(3).uniform(-0.5, 0.5, (3, 3)) * np.array(THICK)
SHAPES = {
    "sphere": (ph.sphere, {"radius": 8.0}),
    "oblique_cube": (ph.cube, {"side": 30.0, "axes": ph.rotation_xyz(20, -15, 30)}),
    "plate": (ph.thin_plates, {"thicknesses": [4.0]}),
    "oblique_tube": (ph.tubes, {"diameters": [6.0], "axis": (0, 1, 1)}),
    "tube_within_slices": (ph.tubes, {"diameters": [10.0], "axis": (0, 1, 0)}),
}


def _fill(labels: Volume) -> Volume:
    return interpolate_labels(labels, target_spacing_mm=1.0).volume


def _errors(mesh, solid) -> tuple[float, float]:
    """Mean distance to the true surface (mm) and mean angle to its normal (degrees), by area."""
    points, area = surface_samples(mesh, 1.5)
    distance = np.average(np.abs(solid.signed_distance(points)), weights=area)
    centre, vector = mesh.points[mesh.triangles].mean(axis=1), mesh.area_vectors()
    step = 1e-4 * np.eye(3)
    normal = [solid.signed_distance(centre + e) - solid.signed_distance(centre - e) for e in step]
    normal = np.stack(normal, axis=1)
    size = np.linalg.norm(vector, axis=1)
    cosine = np.abs(np.einsum("ij,ij->i", vector, normal))
    cosine /= np.maximum(size * np.linalg.norm(normal, axis=1), 1e-30)
    return distance, np.average(np.degrees(np.arccos(np.clip(cosine, 0, 1))), weights=size)


@pytest.mark.parametrize("make, options", SHAPES.values(), ids=SHAPES.keys())
def test_filled_slices_remove_the_steps_and_keep_the_measured_slices(make, options):
    boundary, smoothed, filled = [], [], []
    for shift in SHIFTS:
        p = make(spacing=THICK, grid_shift=tuple(shift), subsamples=1, **options)
        ((key, solid),) = p.truth.items()
        plain = build_meshes(p.labels, p.table).meshes[key]
        m = build_meshes(p.labels, p.table, filled=_fill(p.labels)).meshes[key]
        boundary.append(_errors(plain.reference, solid))
        smoothed.append(_errors(plain.display, solid))
        filled.append(_errors(m.display, solid))
        # Every voxel centre of the scan stays on the side its label says.
        assert np.array_equal(revoxelise(m.display, p.labels), p.mask(key).data)
        result = check_roundtrip(m.display, p.labels, 1)
        assert result.passed, [g for g in result.gates if g.stops_pipeline]
        assert mesh_stats(m.display).watertight
    boundary, smoothed, filled = (np.mean(e, axis=0) for e in (boundary, smoothed, filled))
    # Flat walls that follow the grid are already right; rounding their rims costs a little.
    assert filled[0] < (boundary[0] + 0.06 if make is ph.thin_plates else 0.65 * boundary[0])
    assert filled[0] < smoothed[0]
    assert filled[1] < 0.85 * smoothed[1]


def test_the_reference_and_its_volume_stay_on_the_measured_labels(tmp_path):
    p = ph.nested_shells(spacing=THICK)
    plain = build_meshes(p.labels, p.table)
    filled = build_meshes(p.labels, p.table, filled=_fill(p.labels))
    for key, m in filled.meshes.items():
        assert m.filled and not plain.meshes[key].filled
        assert np.array_equal(revoxelise(m.reference, p.labels), p.mask(key).data)
        assert np.allclose(
            np.unique(m.reference.points.round(6), axis=0),
            np.unique(plain.meshes[key].reference.points.round(6), axis=0),
        )
        voxels = p.mask(key).data.sum() * p.labels.voxel_volume_mm3
        assert mesh_stats(m.display).signed_volume_mm3 == pytest.approx(voxels, rel=0.02)
    # The label travels to disk, so that a viewer can say what was filled in.
    manifest = save_mesh_set(filled, tmp_path)
    assert all(e.filled_between_slices for e in manifest.meshes)
    loaded = load_mesh_set(tmp_path).meshes["core"]
    assert loaded.filled
    with pytest.raises(ValueError, match="different points"):
        loaded.display_displacement_mm()


@pytest.mark.parametrize("reversed_axes", [(), (2,), (0, 1, 2)])
def test_sides_survive_filling_at_every_level(reversed_axes):
    p = ph.chiral_block(spacing=THICK, reversed_axes=reversed_axes)
    meshes = build_meshes(p.labels, p.table, filled=_fill(p.labels))
    for level in build_levels(meshes):
        centre = {k: x.mesh.points.mean(axis=0) for k, x in level.meshes.items()}
        assert centre["marker_right"][0] < centre["block"][0] - 20
        assert centre["marker_anterior"][1] < centre["block"][1] - 20
        assert centre["marker_superior"][2] > centre["block"][2] + 20
        for key, x in level.meshes.items():
            assert mesh_stats(x.mesh).signed_volume_mm3 > 0
            tolerance = np.linalg.norm(THICK) + level.bound_mm
            assert np.abs(p.truth[key].signed_distance(x.mesh.points)).max() <= tolerance
            label = p.table.by_key(key).label
            assert check_roundtrip(x.mesh, p.labels, label, key).passed, (level.name, key)


def test_a_structure_that_filling_would_shrink_keeps_its_measured_slices():
    # A 4 mm tube that moves 5 mm sideways per slice: its outlines never overlap.
    lying = ph.tubes([4.0], THICK, axis=(0, 1, 1), subsamples=1, length=40.0)
    ball = ph.sphere(8.0, THICK, centre=(20.0, 0, 0), shape=lying.labels.shape, subsamples=1)
    index = np.argwhere(np.ones(lying.labels.shape, bool))
    inside = ball.truth["sphere"].signed_distance(lying.labels.index_to_patient(index)) <= 0
    data = lying.labels.data.copy()
    data[inside.reshape(data.shape)] = 2
    base = lying.table.structures[0]
    table = StructureTable(
        structures=[
            base.model_copy(update={"key": "tube"}),
            base.model_copy(update={"key": "ball", "label": 2}),
        ]
    )
    labels = lying.labels.with_data(data)
    meshes = build_meshes(labels, table, filled=_fill(labels)).meshes
    assert meshes["ball"].filled and not meshes["tube"].filled
    for key, m in meshes.items():
        result = check_roundtrip(m.display, labels, m.structure.label, key)
        assert result.passed, [g for g in result.gates if g.stops_pipeline]
        assert m.display_displacement_mm().max() < 0.6


def test_a_filled_map_that_changes_the_scan_is_refused():
    p = ph.sphere(8.0, spacing=THICK)
    good = _fill(p.labels)
    n = good.shape[2] // p.labels.shape[2]
    data = good.data.copy()
    data[data.shape[0] // 2, data.shape[1] // 2, n * (p.labels.shape[2] // 2) + n // 2] = 0
    with pytest.raises(ValueError, match="changes a measured slice"):
        build_meshes(p.labels, p.table, filled=good.with_data(data))
    affine = good.affine.copy()
    affine[2, 3] += 1.0
    with pytest.raises(ValueError, match="does not cover the box"):
        build_meshes(p.labels, p.table, filled=Volume(good.data, affine))
    with pytest.raises(ValueError, match="odd number"):
        build_meshes(p.labels, p.table, filled=Volume(good.data[..., :-1], good.affine))
