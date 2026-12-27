"""The phantoms must match their own analytic truth, and the broken ones must be broken."""

import json

import numpy as np
import pytest

from trasluz import phantoms as ph
from trasluz.core.structures import StructureTable
from trasluz.core.volume import load_nifti

OBLIQUE = ph.rotation_xyz(20, -15, 30)
GRIDS = {
    "isotropic": {"spacing": (1.0, 1.0, 1.0)},
    "thick_slices": {"spacing": (0.5, 0.5, 4.4)},
    "oblique": {"spacing": (0.8, 0.8, 1.5), "direction": OBLIQUE},
    "negative_determinant": {"spacing": (0.8, 0.8, 1.5), "reversed_axes": (1,)},
    "gantry_tilt": {"spacing": (0.8, 0.8, 1.5), "gantry_tilt_deg": 15.0},
}
CENTRE = (-31.0, 12.5, 200.25)


@pytest.mark.parametrize("grid", GRIDS.values(), ids=GRIDS.keys())
@pytest.mark.parametrize("make", [ph.sphere, ph.cube, ph.nested_shells, ph.chiral_block])
def test_voxels_agree_with_the_analytic_solid(make, grid):
    p = make(centre=CENTRE, **grid)
    side = max(p.labels.spacing)
    for key, solid in p.truth.items():
        inside = p.mask(key).data
        centres = p.labels.index_to_patient(np.argwhere(inside))
        assert np.all(solid.signed_distance(centres) <= 0)
        # The centre of mass of the voxels lies within half a voxel of the analytic one.
        assert np.linalg.norm(centres.mean(axis=0) - solid.centroid_lps) < side / 2
        # A shift of the whole surface by half a voxel bounds the volume error of any voxel mask.
        volume = inside.sum() * p.labels.voxel_volume_mm3
        area_bound = 6 * (np.ptp(centres, axis=0).max() + side) ** 2
        assert abs(volume - solid.volume_mm3) < area_bound * side / 2


def test_grid_signs_and_geometry():
    det = {k: ph.sphere(**g).labels.determinant for k, g in GRIDS.items()}
    assert det.pop("negative_determinant") < 0
    assert all(d > 0 for d in det.values())
    odd = ph.make_grid((5, 6, 7), (1, 2, 3), direction=OBLIQUE, reversed_axes=(0, 1, 2))
    assert np.linalg.det(odd[:3, :3]) == pytest.approx(-6)
    assert np.allclose(odd[:3, :3] @ [2, 2.5, 3] + odd[:3, 3], 0)


def test_analytic_volumes_agree_with_random_sampling():
    # An independent check of the formulas: count random points inside each solid.
    rng = np.random.default_rng(1)
    pts = rng.uniform(-25, 25, (400_000, 3))
    solids = [
        ph.Sphere((1, 2, 3), 20),
        ph.Shell((0, 0, 0), 12, 20),
        ph.Box((1, 0, 0), (20, 30, 10), ph.rotation_xyz(10, 20, 30)),
        ph.Cylinder((0, 1, 0), (0, 1, 1), 9, 25),
        ph.chiral_block().truth["block"],
    ]
    for s in solids:
        share = np.mean(s.signed_distance(pts) <= 0)
        assert share * 50**3 == pytest.approx(s.volume_mm3, rel=0.02)


def test_grid_shift_moves_the_grid_and_not_the_solid():
    a, b = ph.sphere(5), ph.sphere(5, grid_shift=(0.3, 0, 0))
    assert a.truth == b.truth
    assert b.labels.patient_to_index([0, 0, 0])[0] % 1 == pytest.approx(0.7)


def test_image_uses_partial_volume_and_labels_do_not():
    p = ph.sphere(10)
    values = np.unique(p.image.data)
    assert values.min() == 0 and values.max() == 100 and len(values) > 3
    assert set(np.unique(p.labels.data)) == {0, 1}
    solid = p.truth["sphere"]
    volume_from_image = p.image.data.sum() / 100 * p.image.voxel_volume_mm3
    assert volume_from_image == pytest.approx(solid.volume_mm3, rel=0.01)


@pytest.mark.parametrize("grid", GRIDS.values(), ids=GRIDS.keys())
def test_chiral_markers_are_where_the_patient_axes_say(grid):
    p = ph.chiral_block(centre=CENTRE, **grid)
    c = {k: p.labels.index_to_patient(np.argwhere(p.mask(k).data)).mean(axis=0) for k in p.truth}
    block = np.array(CENTRE)
    assert c["marker_right"][0] < block[0] - 25
    assert c["marker_anterior"][1] < block[1] - 20
    assert c["marker_superior"][2] > block[2] + 25


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_mirror_changes_the_patient_but_not_the_affine(axis):
    p = ph.chiral_block()
    m = ph.mirror_without_affine(p.labels, axis)
    assert np.array_equal(m.affine, p.labels.affine)
    assert not np.array_equal(m.data, p.labels.data)
    key = ("marker_right", "marker_anterior", "marker_superior")[axis]
    label = p.table.by_key(key).label
    before, after = (
        v.index_to_patient(np.argwhere(v.data == label)).mean(axis=0)[axis] for v in (p.labels, m)
    )
    assert before * after < 0  # the marker is now on the opposite side


def test_a_legitimate_negative_determinant_is_not_a_mirror():
    a = ph.chiral_block().labels
    b = ph.chiral_block(reversed_axes=(0,)).labels
    assert a.determinant > 0 > b.determinant
    points = a.index_to_patient(np.argwhere(a.data > 0))
    index = np.rint(b.patient_to_index(points)).astype(int)
    assert np.array_equal(b.data[tuple(index.T)], a.data[a.data > 0])


def test_dropped_and_duplicated_slices():
    v = ph.chiral_block(spacing=(1, 1, 2)).labels
    gaps = lambda s: np.linalg.norm(np.diff(s.positions_lps_mm, axis=0), axis=1)
    dropped = ph.drop_slice(v, 10)
    assert dropped.volume.shape[2] == v.shape[2] - 1
    assert sorted(set(gaps(dropped).round(6))) == [2, 4]
    assert np.array_equal(dropped.volume.data[:, :, 10], v.data[:, :, 11])
    double = ph.duplicate_slice(v, 10)
    assert double.volume.shape[2] == v.shape[2] + 1
    assert sorted(set(gaps(double).round(6))) == [0, 2]
    assert np.array_equal(double.volume.data[:, :, 10], double.volume.data[:, :, 11])
    with pytest.raises(ValueError):
        ph.drop_slice(v, 0)


def test_saved_phantom_reads_back(tmp_path):
    p = ph.nested_shells(spacing=(1, 1, 2), direction=OBLIQUE)
    p.save(tmp_path)
    labels = load_nifti(tmp_path / "labels.nii.gz")
    assert np.array_equal(labels.data, p.labels.data)
    assert labels.same_grid(p.labels, tol_mm=1e-3)
    assert StructureTable.load(tmp_path / "structures.json") == p.table
    truth = json.loads((tmp_path / "truth.json").read_text())
    assert truth["structures"]["core"]["volume_mm3"] == pytest.approx(4 / 3 * np.pi * 8**3)
