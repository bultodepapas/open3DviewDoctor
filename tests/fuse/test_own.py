"""The spine model's own finer map between the slices: used where nothing better is, and said."""

import numpy as np
import pytest
from series_phantom import CENTRE, inside, labels
from test_fuse import wrong_mm3

from trasluz.core.gates import Outcome
from trasluz.core.hashing import HashMismatch, write_sidecar
from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume, save_nifti
from trasluz.fuse.own import model_between
from trasluz.prepare import check_measured_slices, interpolate_labels

BONE, CORD, SACRUM = 141, 101, 150
SAID = {"spine_model": {"used": True, "labels_on_its_own_grid": "fine.nii.gz"}}


def structure(label, key):
    return Structure(label=label, key=key, clinical_name=key, name_en=key, name_es=key, model="x")


TABLE = StructureTable(
    structures=[structure(BONE, "vertebrae_L1"), structure(CORD, "spinal_cord"), structure(7, "liver"),
                structure(SACRUM, "sacrum")]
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
