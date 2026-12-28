"""The spine model's own finer map between the slices: used where nothing better is, and said."""

import numpy as np
import pytest
from series_phantom import CENTRE, inside, labels
from test_fuse import wrong_mm3

from trasluz.core.gates import Outcome
from trasluz.core.hashing import HashMismatch, write_sidecar
from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume, save_nifti
from trasluz.fuse.own import held_within, model_between, taken_as_is
from trasluz.prepare import check_measured_slices, interpolate_labels

BONE, CORD, CANAL, SACRUM, DISC = 141, 101, 102, 150, 191
SAID = {"spine_model": {"used": True, "labels_on_its_own_grid": "fine.nii.gz"}}


def structure(label, key):
    return Structure(label=label, key=key, clinical_name=key, name_en=key, name_es=key, model="x")


TABLE = StructureTable(
    structures=[structure(BONE, "vertebrae_L1"), structure(CORD, "spinal_cord"), structure(7, "liver"),
                structure(SACRUM, "sacrum"), structure(DISC, "intervertebral_disc_L1_L2"),
                structure(CANAL, "spinal_canal")]
)


def fine_map(folder, number=BONE - 100):
    """The solid on an even grid of 1 mm, in the model's own numbers."""
    affine = np.eye(4)
    affine[:3, 3] = CENTRE - 30
    ijk = np.stack(np.meshgrid(*[np.arange(61)] * 3, indexing="ij"), -1)
    save_nifti(Volume((inside(ijk + affine[:3, 3]) * number).astype(np.uint8), affine), folder / "fine.nii.gz")
    write_sidecar(folder / "fine.nii.gz")


def drawn(label=BONE):
    seen = labels("sag")
    return seen.with_data(np.where(seen.data > 0, label, 0).astype(np.uint8))


def filled(own, view, wanted, **more):
    return interpolate_labels(own, target_spacing_mm=1.0, model_view=view, model_view_for=wanted, **more)


def test_the_models_own_map_makes_the_shape_between_the_slices_truer(tmp_path):
    fine_map(tmp_path)
    own = drawn()
    view, wanted = model_between(tmp_path, SAID, own, TABLE, 1.0)
    assert wanted == [BONE]
    alone, both = interpolate_labels(own, target_spacing_mm=1.0), filled(own, view, wanted)
    (row,) = both.record.structures
    assert row.model_between and not row.other_series
    assert wrong_mm3(both.volume) < 0.85 * wrong_mm3(alone.volume)
    assert check_measured_slices(own, both).outcome is Outcome.PASS


def test_a_disc_takes_the_models_shape_as_it_is(tmp_path):
    fine_map(tmp_path, DISC - 100)
    own = drawn(DISC)
    view, wanted = model_between(tmp_path, SAID, own, TABLE, 1.0)
    assert taken_as_is(wanted, TABLE) == [DISC]
    assert taken_as_is([BONE], TABLE) == []
    departs = filled(own, view, wanted)
    as_is = filled(own, view, wanted, model_view_as_is_for=[DISC])
    assert as_is.record.structures[0].model_between and as_is.record.structures[0].model_as_is
    assert not departs.record.structures[0].model_as_is
    assert wrong_mm3(as_is.volume) < wrong_mm3(departs.volume)
    assert check_measured_slices(own, as_is).outcome is Outcome.PASS
    # Refused by gate 5: back to the slices alone.
    back = filled(own, view, wanted, model_view_as_is_for=[DISC], usual_reach_for=[DISC])
    assert not back.record.structures[0].model_as_is


def tubes(own_mm):
    """A bent canal of 16 mm with a cord of 7 mm in it: sagittal slices ``own_mm`` apart and the map."""
    out = []
    for step in (own_mm, 1.0):
        affine = np.diag([step, 1.0, 1.0, 1.0])
        affine[0, 3] = -(39 // step) / 2 * step
        shape = (int(39 // step) + 1, 60, 70)
        x, y, z = (i * s + o for i, s, o in zip(np.indices(shape), (step, 1, 1), (affine[0, 3], 0, 0)))
        r = np.hypot(x - 4 * np.sin(z / 15), y - 30)
        out.append(Volume(np.where(r < 3.5, 1, np.where(r < 8, 2, 0)).astype(np.uint8), affine))
    return out


def test_the_canal_comes_from_the_map_and_the_cord_in_it_stays_as_the_slices_say(tmp_path):
    own, fine = tubes(3.0)
    own = own.with_data(np.where(own.data > 0, own.data + 100, 0).astype(np.uint8))
    save_nifti(fine, tmp_path / "fine.nii.gz")
    write_sidecar(tmp_path / "fine.nii.gz")
    view, wanted = model_between(tmp_path, SAID, own, TABLE, 1.0)
    assert wanted == [CANAL] and held_within(wanted, TABLE) == {CANAL: CORD}
    assert held_within([DISC], TABLE) == {}
    alone = interpolate_labels(own, target_spacing_mm=1.0)
    both = filled(own, view, wanted, model_view_as_is_for=[CANAL], model_view_holds={CANAL: CORD})
    # All that the slices alone give the cord, and next to nothing more: it never gives way.
    before, now = (v.volume.data == CORD for v in (alone, both))
    assert now[before].all() and np.count_nonzero(now) < 1.05 * np.count_nonzero(before)
    canal = {r.label: r for r in both.record.structures}[CANAL]
    assert canal.model_as_is and check_measured_slices(own, both).outcome is Outcome.PASS
    # Nothing is left open between the two: around every cord voxel there is cord or canal.
    cord, taken = both.volume.data == CORD, both.volume.data > 0
    for axis in (1, 2):
        for step in (1, -1):
            assert taken[np.roll(cord, step, axis)].all()
    # The outer border is nearer to the truth, which is the map here.
    truth = fine.data > 0
    n = min(truth.shape[0], taken.shape[0])
    offset = round(fine.affine[0, 3] - both.volume.affine[0, 3])
    a, b = (max(offset, 0), max(-offset, 0))
    m = min(n - a, n - b)
    wrong = [np.count_nonzero((v.volume.data > 0)[a : a + m] != truth[b : b + m]) for v in (alone, both)]
    assert wrong[1] < 0.7 * wrong[0]


def test_nothing_of_the_map_counts_where_it_does_not_reach(tmp_path):
    fine_map(tmp_path, DISC - 100)
    own = drawn(DISC)
    view, wanted = model_between(tmp_path, SAID, own, TABLE, 1.0)
    blind = type(view)(view.labels, view.outline, view.weight.with_data(np.zeros_like(view.weight.data)))
    got = filled(own, blind, wanted, model_view_as_is_for=[DISC])
    assert np.array_equal(got.volume.data, interpolate_labels(own, target_spacing_mm=1.0).volume.data)


def test_a_surface_that_gate_5_refused_goes_back_to_the_slices_alone(tmp_path):
    fine_map(tmp_path)
    own = drawn()
    got = filled(own, *model_between(tmp_path, SAID, own, TABLE, 1.0), usual_reach_for=[BONE])
    assert not got.record.structures[0].model_between
    usual = interpolate_labels(own, target_spacing_mm=1.0, usual_reach_for=[BONE])
    assert np.array_equal(got.volume.data, usual.volume.data)


def test_another_series_that_helps_comes_first(tmp_path):
    from trasluz.fuse.view import side_view
    from trasluz.prepare import filled_grid

    fine_map(tmp_path)
    own = drawn()
    views = []
    for plane in ("ax", "cor"):
        seen = labels(plane)
        seen = seen.with_data(np.where(seen.data > 0, BONE, 0).astype(np.uint8))
        views.append(side_view(seen, None, np.eye(4), filled_grid(own, 1.0)))
    got = filled(own, *model_between(tmp_path, SAID, own, TABLE, 1.0), others=views)
    (row,) = got.record.structures
    assert row.other_series and not row.model_between


def test_nothing_without_the_spine_model_or_for_what_it_did_not_draw(tmp_path):
    fine_map(tmp_path)
    for said in (None, {}, {"spine_model": {"used": False}}):
        assert model_between(tmp_path, said, drawn(), TABLE, 1.0) == (None, [])
    for other in (CORD, SACRUM, 7):
        assert model_between(tmp_path, SAID, drawn(other), TABLE, 1.0) == (None, [])


def test_a_map_that_changed_after_it_was_written_is_refused(tmp_path):
    fine_map(tmp_path)
    (tmp_path / "fine.nii.gz").write_bytes(b"something else")
    with pytest.raises(HashMismatch):
        model_between(tmp_path, SAID, drawn(), TABLE, 1.0)
