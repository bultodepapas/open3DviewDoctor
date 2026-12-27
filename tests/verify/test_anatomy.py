"""Gate 3 on a box phantom with one defect at a time."""

import numpy as np
import pytest
from anatomy_phantom import GRIDS, TRUNK, build, mirrored, swap_labels

from trasluz.core.gates import Outcome
from trasluz.core.structures import State
from trasluz.verify import anatomy
from trasluz.verify._labels import measure
from trasluz.verify.anatomy import check_anatomy, cut_off_structures, structure_state


@pytest.fixture(autouse=True)
def no_reference(monkeypatch):
    """The phantom's boxes are not organs: judge them without the installed size and HU ranges."""
    monkeypatch.setattr(anatomy, "reference_ranges", lambda: {"structures": {}, "source": None})


def pick(results, check, key=None):
    return next(r for r in results if r.check == check and r.structure == key)


@pytest.mark.parametrize("grid", GRIDS)
def test_correct_layout_raises_nothing(grid):
    volume, table = build(grid=grid)
    results = check_anatomy(volume, table)
    assert [r for r in results if r.outcome in (Outcome.WARN, Outcome.FAIL)] == []
    assert all(r.gate == 3 and r.kind == "soft" for r in results)
    assert cut_off_structures(results) == set()
    assert {structure_state(results, s.key) for s in table.structures} == {State.CONSISTENT}


@pytest.mark.parametrize("grid", GRIDS)
def test_mirrored_array_and_swapped_labels_fail_the_pair(grid):
    volume, table = build(grid=grid)
    for wrong in (mirrored(volume), swap_labels(volume, table)):
        results = check_anatomy(wrong, table)
        for key in ("kidney_left", "kidney_right"):
            assert pick(results, "paired_side", key).outcome == Outcome.FAIL
            assert structure_state(results, key) == State.CARE


@pytest.mark.parametrize("grid", ["axial_lps", "nifti_ras", "sagittal_thick", "negative_determinant"])
def test_truncated_structure_is_partial_and_asks_for_care(grid):
    parts = TRUNK | {"liver": ((-90, -10, 60), (80, 60, 60))}  # reaches past x = -115
    volume, table = build(parts, grid=grid)
    results = check_anatomy(volume, table)
    edge = pick(results, "touches_scan_edge", "liver")
    assert edge.outcome == Outcome.FAIL
    assert edge.values["faces"] == ["right"]
    assert cut_off_structures(results) == {"liver"}
    assert structure_state(results, "liver") == State.CARE
    assert structure_state(results, "spleen") == State.CONSISTENT


def test_a_structure_one_voxel_from_the_edge_is_flagged():
    volume, table = build({"liver": ((0, 0, 0), (60, 60, 60))})
    affine = volume.affine.copy()
    affine[:3, :3] = np.eye(3)  # 1 mm voxels
    index = np.argwhere(volume.data)
    low = index[:, 0].min()
    cropped = type(volume)(volume.data[low - 1 :], affine)
    edge = pick(check_anatomy(cropped, table), "touches_scan_edge", "liver")
    assert (edge.outcome, edge.values["distance_to_edge_mm"]) == (Outcome.WARN, 1.0)


def test_fragments_are_reported():
    parts = TRUNK | {"spleen": [((80, 30, 60), (30, 40, 50)), ((80, -40, -40), (20, 20, 40))]}
    r = pick(check_anatomy(*build(parts)), "connected_components", "spleen")
    assert r.outcome == Outcome.WARN
    assert r.values["components"] == 2
    # Box volumes: 60000 and 16000 mm3. Sampling on the grid moves the share a little.
    assert r.values["largest_share"] == pytest.approx(60000 / 76000, abs=0.03)


def test_parts_of_a_group_label_are_not_judged():
    parts = {"vertebrae": [((0, 50, z), (36, 24, 20)) for z in (-60, 0, 60)]}
    r = pick(check_anatomy(*build(parts)), "connected_components", "vertebrae")
    assert (r.outcome, r.values["components"]) == (Outcome.NOT_RUN, 3)


def test_minimum_volume(monkeypatch):
    ref = {"structures": {"spleen": {"min_volume_mm3": 100_000}, "liver": {"min_volume_mm3": 1000}}}
    monkeypatch.setattr(anatomy, "reference_ranges", lambda: ref)
    results = check_anatomy(*build())
    assert pick(results, "minimum_volume", "spleen").outcome == Outcome.WARN  # its box holds 60000 mm3
    assert pick(results, "minimum_volume", "liver").outcome == Outcome.PASS
    assert pick(results, "minimum_volume", "aorta").outcome == Outcome.NOT_RUN


def test_label_that_crosses_the_middle():
    parts = TRUNK | {"kidney_left": [((50, 40, 10), (30, 30, 50)), ((-80, 40, -60), (20, 30, 30))]}
    results = check_anatomy(*build(parts))
    r = pick(results, "paired_side", "kidney_left")
    assert r.outcome == Outcome.WARN
    assert r.values["share_beyond_middle"] > 0.2
    assert pick(results, "paired_side", "kidney_right").outcome == Outcome.PASS


def test_vertebrae_in_order():
    r = pick(check_anatomy(*build()), "vertebra_sequence")
    assert r.outcome == Outcome.PASS
    assert (r.values["count"], r.values["first"], r.values["last"]) == (7, "T11", "L5")
    assert r.values["step_mm"] == pytest.approx([25] * 6, abs=2.6)


def test_skipped_vertebra():
    results = check_anatomy(*build({k: v for k, v in TRUNK.items() if k != "vertebrae_L2"}))
    r = pick(results, "vertebra_sequence")
    assert (r.outcome, r.values["skipped"]) == (Outcome.WARN, ["L2"])
    assert pick(results, "vertebra_sequence", "vertebrae_L1").outcome == Outcome.WARN
    assert pick(results, "vertebra_sequence", "vertebrae_L3").outcome == Outcome.WARN
    assert pick(results, "vertebra_sequence", "vertebrae_L5").outcome == Outcome.PASS


def test_vertebrae_out_of_order():
    parts = dict(TRUNK)
    parts["vertebrae_L2"], parts["vertebrae_L3"] = parts["vertebrae_L3"], parts["vertebrae_L2"]
    r = pick(check_anatomy(*build(parts)), "vertebra_sequence")
    assert (r.outcome, r.values["out_of_order"]) == (Outcome.WARN, ["L3"])


def test_level_names_that_hide_a_missing_vertebra():
    """The names run on without a gap, but one step is twice as long as its neighbours."""
    z = {"T11": 95, "T12": 70, "L1": 45, "L2": 20, "L3": -30, "L4": -55, "L5": -80}
    parts = {f"vertebrae_{k}": ((0, 50, v), (36, 24, 18)) for k, v in z.items()}
    r = pick(check_anatomy(*build(parts)), "vertebra_sequence")
    assert (r.outcome, r.values["wide_gap_above"]) == (Outcome.WARN, ["L3"])


def test_one_label_for_all_vertebrae_cannot_be_checked():
    r = pick(check_anatomy(*build({"vertebrae": ((0, 50, 0), (36, 24, 120))})), "vertebra_sequence")
    assert r.outcome == Outcome.NOT_RUN


def test_skipped_rib():
    parts = {f"rib_left_{i}": ((60, 0, 95 - 12 * i), (60, 8, 6)) for i in range(1, 9) if i != 4}
    results = check_anatomy(*build(parts))
    assert pick(results, "rib_sequence_left").values["skipped"] == ["4"]
    assert pick(results, "paired_side", "rib_left_1").outcome == Outcome.NOT_RUN


def test_a_short_last_rib_is_not_out_of_order():
    """Rib 11 slopes far down to the front, so its centre lies below that of the short rib 12."""
    slope = [((60, 55 - 14 * i, 60 - 14 * i), (20, 16, 16)) for i in range(6)]
    parts = {"rib_left_11": slope, "rib_left_12": ((60, 50, 36), (20, 20, 8))}
    volume, table = build(parts)
    centre = {k: v.centroid[2] for k, v in measure(volume, table).items()}
    assert centre["rib_left_12"] > centre["rib_left_11"]
    assert pick(check_anatomy(volume, table), "rib_sequence_left").outcome == Outcome.PASS


def test_a_vertebra_cut_by_the_scan_does_not_upset_its_neighbours():
    """What is left of a cut vertebra can be centred anywhere: here far from the next one."""
    parts = {f"vertebrae_L{i}": ((0, 50, 80 - 25 * i), (36, 24, 20)) for i in range(1, 6)}
    parts["vertebrae_T12"] = ((0, 0, 104), (36, 24, 8))
    r = pick(check_anatomy(*build(parts)), "vertebra_sequence")
    assert (r.outcome, r.values["cut_off_not_placed"], r.values["first"]) == (Outcome.PASS, ["T12"], "T12")


def test_intensity_only_on_ct(monkeypatch):
    ref = {"structures": {"liver": {"hu_low": 0, "hu_high": 200}, "spleen": {"hu_low": 0, "hu_high": 200}}}
    monkeypatch.setattr(anatomy, "reference_ranges", lambda: ref)
    volume, table = build()
    values = np.full(volume.shape, 60, dtype=np.int16)
    values[volume.data == table.by_key("spleen").label] = -800
    image = volume.with_data(values)
    ct = check_anatomy(volume, table, image, "CT")
    assert pick(ct, "ct_intensity", "liver").outcome == Outcome.PASS
    spleen = pick(ct, "ct_intensity", "spleen")
    assert (spleen.outcome, spleen.values["median_hu"]) == (Outcome.WARN, -800.0)
    assert pick(ct, "ct_intensity", "aorta").outcome == Outcome.NOT_RUN
    mr = [r for r in check_anatomy(volume, table, image, "MR") if r.check == "ct_intensity"]
    assert len(mr) == len(table.structures)
    assert {r.outcome for r in mr} == {Outcome.NOT_RUN}  # said, not left out


def test_image_on_another_grid_is_refused():
    volume, table = build()
    other, _ = build(grid="nifti_ras")
    with pytest.raises(ValueError, match="same grid"):
        check_anatomy(volume, table, other, "CT")


def test_installed_limits_state_their_origin(monkeypatch):
    monkeypatch.undo()
    ref = anatomy.reference_ranges()
    assert "zenodo" in ref["source"] and "not ranges of healthy anatomy" in ref["limits"]
    for key, limits in ref["structures"].items():
        assert limits.get("hu_low", 0) < limits.get("hu_high", 1), key
        assert "n_hu" in limits or "hu_low" not in limits, key
