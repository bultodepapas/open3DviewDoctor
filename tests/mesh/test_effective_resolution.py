"""Smoothing of labels made on a coarser grid, against the analytic truth.

The thresholds are measured with trasluz 0.0.1 and VTK 9.7.3 over 8 positions of the
coarse grid, and rounded away from the measurement.
"""

import numpy as np
import pytest
from terraces import MODEL_MM, SCAN_MM, terraced

from trasluz import phantoms as ph
from trasluz.core.volume import Volume
from trasluz.mesh import DisplayParameters, build_meshes, mesh_stats
from trasluz.mesh.distance import surface_samples, weighted_percentile
from trasluz.verify.roundtrip import check_roundtrip

SHIFTS = np.random.default_rng(7).uniform(-0.75, 0.75, (4, 3))
TURN = ph.rotation_xyz(20, -15, 30)
MODEL = DisplayParameters(model_resolution_mm=MODEL_MM)


def _errors(mesh, solid) -> np.ndarray:
    """Mean, 95th percentile and maximum distance to the true surface, by area."""
    points, area = surface_samples(mesh, 1.0)
    d = np.abs(solid.signed_distance(points))
    return np.array([np.average(d, weights=area), weighted_percentile(d, area, 95), d.max()])


def _average(make, **options):
    """Errors of the reference, of smoothing bound by the scan, and of the new rule."""
    rows = []
    for shift in SHIFTS:
        fine, labels = terraced(make, tuple(shift), **options)
        ((key, solid),) = fine.truth.items()
        scan = build_meshes(labels, fine.table).meshes[key]
        model = build_meshes(labels, fine.table, MODEL).meshes[key]
        rows.append([_errors(m, solid) for m in (scan.reference, scan.display, model.display)])
    return np.mean(rows, axis=0)


@pytest.mark.parametrize(
    "make, options, kept",
    [
        (ph.sphere, {"radius": 20.0}, 0.60),
        (ph.sphere, {"radius": 6.0}, 0.70),
        (ph.cube, {"side": 30.0, "axes": TURN}, 0.65),
        (ph.tubes, {"diameters": [7.5], "axis": (0, 1, 1)}, 0.75),
    ],
    ids=["sphere_r20", "sphere_r6", "oblique_cube", "tube_7.5"],
)
def test_terraces_get_closer_to_the_truth(make, options, kept):
    reference, scan_rule, model_rule = _average(make, **options)
    assert np.all(model_rule < reference)
    assert np.all(model_rule[:2] < scan_rule[:2])
    assert np.all(model_rule[:2] <= kept * reference[:2])


def test_where_smoothing_moves_away_from_the_truth():
    # Flat walls on the grid gain nothing, and sharp edges and rims are rounded: the
    # largest error grows, by less than a quarter of a millimetre on average.
    for make, options in (
        (ph.cube, {"side": 30.0}),
        (ph.thin_plates, {"thicknesses": [3.0]}),
        (ph.thin_plates, {"thicknesses": [4.5]}),
    ):
        reference, _, model_rule = _average(make, **options)
        assert model_rule[0] <= reference[0] + 0.01
        assert model_rule[2] > reference[2]
        assert model_rule[2] - reference[2] < 0.25


@pytest.mark.parametrize(
    "make, options",
    [
        (ph.thin_plates, {"thicknesses": [1.5]}),
        (ph.thin_plates, {"thicknesses": [3.0]}),
        (ph.tubes, {"diameters": [2.2], "axis": (0, 1, 1)}),
        (ph.tubes, {"diameters": [3.0], "axis": (0, 1, 1)}),
        (ph.sphere, {"radius": 2.0}),
    ],
    ids=["plate_1.5", "plate_3", "tube_2.2", "tube_3", "sphere_r2"],
)
def test_thin_structures_keep_their_volume_and_do_not_leave_the_truth(make, options):
    for shift in SHIFTS:
        fine, labels = terraced(make, tuple(shift), **options)
        ((key, solid),) = fine.truth.items()
        m = build_meshes(labels, fine.table, MODEL).meshes[key]
        volume = mesh_stats(m.reference).signed_volume_mm3
        assert mesh_stats(m.display).signed_volume_mm3 == pytest.approx(volume, rel=0.02)
        assert mesh_stats(m.display).watertight
        assert _errors(m.display, solid)[0] <= _errors(m.reference, solid)[0] + 0.02
        gates = check_roundtrip(m.display, labels, 1, model_resolution_mm=MODEL_MM)
        assert gates.passed, [g for g in gates.gates if g.stops_pipeline]


def test_opposite_walls_keep_a_third_of_their_distance():
    # Two plates one voxel thick with a gap of one voxel between them.
    data = np.zeros((9, 24, 24), dtype=np.uint8)
    data[3, 4:20, 4:20] = data[5, 4:20, 4:20] = 1
    data[4, 11:13, 11:13] = 1  # a bridge, so that there is something to smooth
    m = build_meshes(Volume(data, np.eye(4)), ph.sphere(3).table, MODEL).meshes["sphere"]
    assert 0 < m.display_displacement_mm().max() <= 1 / 3 + 1e-9


def test_the_reach_is_half_a_scan_voxel_plus_half_a_model_voxel():
    affine = ph.make_grid((4, 4, 4), SCAN_MM, direction=TURN)
    assert MODEL.reach_mm(affine) == pytest.approx([1.15, 1.15, 1.25])
    assert MODEL.bound_mm(affine) == pytest.approx(1.25)
    # Unknown, or finer than the scan: the scan's own voxels set the bound.
    for resolution in (None, 0.5):
        p = DisplayParameters(model_resolution_mm=resolution)
        assert p.reach_mm(affine) == pytest.approx([0.4, 0.4, 0.5])
    fine, labels = terraced(ph.sphere, radius=20.0)
    m = build_meshes(labels, fine.table, MODEL)
    moved = labels.patient_to_index(m.meshes["sphere"].display.points)
    moved -= labels.patient_to_index(m.meshes["sphere"].reference.points)
    assert np.all(np.abs(moved * labels.spacing).max(axis=0) <= MODEL.reach_mm(labels.affine))
    assert m.meshes["sphere"].display_displacement_mm().max() <= m.display_bound_mm


def test_gate_5_counts_in_model_voxels_and_still_catches_a_shifted_mesh():
    fine, labels = terraced(ph.sphere, radius=20.0)
    mesh = build_meshes(labels, fine.table, MODEL).meshes["sphere"].display
    result = check_roundtrip(mesh, labels, 1, model_resolution_mm=MODEL_MM)
    assert result.passed
    assert result.deviation.max_voxels == pytest.approx(result.deviation.max_mm / MODEL_MM)
    away = type(mesh)(mesh.points + [2.5, 0, 0], mesh.triangles)
    assert not check_roundtrip(away, labels, 1, model_resolution_mm=MODEL_MM).passed


def test_threads_do_not_change_the_result(monkeypatch):
    fine, labels = terraced(ph.nested_shells)
    results = []
    for threads in ("1", "4"):
        monkeypatch.setenv("TRASLUZ_THREADS", threads)
        results.append(build_meshes(labels, fine.table, MODEL).meshes)
    for key, m in results[0].items():
        assert np.array_equal(m.display.triangles, results[1][key].display.triangles)
        assert np.allclose(m.display.points, results[1][key].display.points, atol=1e-4)
