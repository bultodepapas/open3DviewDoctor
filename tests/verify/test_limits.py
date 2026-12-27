"""Each limit of gates 2 and 3, just inside and just outside, on boxes placed to the millimetre.

The numbers are the limits the documents and the modules state. They are repeated here on
purpose: a test that read them from the module would follow any change.
"""

import numpy as np
import pytest
from anatomy_phantom import build, table_for

from trasluz.core.gates import Outcome
from trasluz.core.volume import Volume
from trasluz.verify import anatomy, orientation
from trasluz.verify.anatomy import check_anatomy
from trasluz.verify.orientation import check_orientation


@pytest.fixture(autouse=True)
def no_reference(monkeypatch):
    monkeypatch.setattr(anatomy, "reference_ranges", lambda: {"structures": {}, "source": None})


def boxes(parts, shape=(240, 120, 260)):
    """A 1 mm grid with its origin at zero; each part is (first corner, size) in voxels."""
    data = np.zeros(shape, np.uint8)
    for label, (corner, size) in enumerate(parts.values(), start=1):
        data[tuple(slice(c, c + s) for c, s in zip(corner, size, strict=True))] = label
    return Volume(data, np.eye(4)), table_for(parts)


def gate2(parts, check):
    return next(r for r in check_orientation(*boxes(parts)) if r.check == check)


def gate3(parts, check, key):
    results = check_anatomy(*boxes(parts))
    return next(r for r in results if r.check == check and r.structure == key)


P, W, F = Outcome.PASS, Outcome.WARN, Outcome.FAIL


# -- gate 2 -----------------------------------------------------------------------------


@pytest.mark.parametrize(("apart", "outcome"), [(5, P), (4, W), (-4, W), (-5, F)])
def test_pair_margin_is_5_mm(apart, outcome):
    # The members lie one above the other, so that they can overlap from left to right.
    parts = {
        "kidney_left": ((100 + apart, 40, 40), (30, 30, 30)),
        "kidney_right": ((100, 40, 100), (30, 30, 30)),
    }
    result = gate2(parts, "paired_sides")
    assert result.values["left_minus_right_mm"] == [apart]
    assert result.outcome is outcome
    assert gate3(parts, "paired_side", "kidney_left").outcome is outcome


@pytest.mark.parametrize(("apart", "outcome"), [(10, P), (9, W), (-9, W), (-10, F)])
def test_organ_margin_is_10_mm(apart, outcome):
    parts = {
        "liver": ((100, 20, 20), (40, 40, 80)),
        "spleen": ((100 + apart, 20, 120), (40, 40, 30)),
    }
    result = gate2(parts, "organ_sides")
    assert result.values["signed_distance_mm"] == [apart]
    assert result.outcome is outcome


@pytest.mark.parametrize(("height", "outcome"), [(80, P), (79, W)])
def test_the_liver_label_is_at_least_twice_the_spleen_label(height, outcome):
    parts = {
        "liver": ((40, 20, 20), (40, 40, height)),
        "spleen": ((140, 20, 20), (40, 40, 40)),
    }
    assert gate2(parts, "liver_spleen_size").outcome is outcome


@pytest.mark.parametrize(("apart", "outcome"), [(5, P), (4, W)])
def test_vessel_margin_is_5_mm(apart, outcome):
    parts = {
        "aorta": ((100 + apart, 20, 20), (10, 10, 100)),
        "inferior_vena_cava": ((100, 50, 20), (10, 10, 100)),
    }
    result = gate2(parts, "vessel_sides")
    assert result.values["aorta_minus_cava_mm"] == apart
    assert result.outcome is outcome


@pytest.mark.parametrize(("offset", "outcome"), [(5.1, P), (4.9, W), (-4.9, W), (-5.1, F)])
def test_heart_margin_is_5_mm(monkeypatch, offset, outcome):
    monkeypatch.setattr(orientation, "heart_tip_offset", lambda points: offset)
    assert gate2({"heart": ((60, 40, 40), (40, 40, 60))}, "heart_tip").outcome is outcome


@pytest.mark.parametrize(("depth", "outcome"), [(10, F), (9, W)])
def test_a_label_below_1000_mm3_does_not_stop_a_study(depth, outcome):
    parts = {
        "femur_left": ((60, 20, 20), (10, 10, depth)),
        "femur_right": ((120, 20, 20), (10, 10, depth)),
    }
    assert gate2(parts, "paired_sides").outcome is outcome


# -- gate 3 -----------------------------------------------------------------------------------


@pytest.mark.parametrize(("other", "outcome"), [(10, P), (11, W)])
def test_ninety_percent_of_a_label_is_in_one_piece(other, outcome):
    volume, table = boxes({"liver": ((20, 20, 20), (10, 10, 100 - other))})
    volume.data[100:110, 20:30, 20 : 20 + other] = 1
    results = check_anatomy(volume, table)
    assert next(r for r in results if r.check == "connected_components").outcome is outcome


@pytest.mark.parametrize(("across", "outcome"), [(5, P), (6, W)])
def test_five_percent_of_a_label_may_cross_the_middle(across, outcome):
    volume, table = boxes(
        {
            "kidney_left": ((140, 20, 20), (10, 10, 100 - across)),
            "kidney_right": ((40, 20, 20), (10, 10, 100)),
        }
    )
    volume.data[60:70, 20:30, 20 : 20 + across] = 1
    results = check_anatomy(volume, table)
    left = next(r for r in results if r.check == "paired_side" and r.structure == "kidney_left")
    assert left.values["share_beyond_middle"] == pytest.approx(across / 100)
    assert left.outcome is outcome


@pytest.mark.parametrize(("gap", "outcome"), [(40, P), (41, W)])
def test_a_level_1_6_times_as_far_as_its_neighbours(gap, outcome):
    # Steps of 25 mm, and one of 40 (1.6 times) or 41 mm.
    tops = np.cumsum([0, 25, 25, gap, 25, 25])
    parts = {
        f"vertebrae_{lv}": ((100, 60, 220 - int(z)), (30, 20, 15))
        for lv, z in zip(("T11", "T12", "L1", "L2", "L3", "L4"), tops, strict=True)
    }
    assert gate3(parts, "vertebra_sequence", None).outcome is outcome


@pytest.mark.parametrize(("voxels", "few"), [(10, False), (9, True)])
def test_fewest_voxels(voxels, few):
    result = gate3({"liver": ((20, 20, 20), (1, 1, voxels))}, "minimum_volume", "liver")
    assert (result.outcome is W) is few


@pytest.mark.parametrize(("layers", "spacing", "near"), [(1, 1.5, True), (1, 1.51, False)])
def test_near_the_edge_is_1_5_mm(layers, spacing, near):
    data = np.zeros((30, 30, 30), np.uint8)
    data[layers:20, 5:20, 5:20] = 1
    volume = Volume(data, np.diag([spacing, 2.0, 2.0, 1.0]))
    results = check_anatomy(volume, table_for(["liver"]))
    edge = next(r for r in results if r.check == "touches_scan_edge")
    assert edge.outcome is (W if near else P)


def test_the_trunk_phantom_stays_clear_of_every_limit():
    assert {r.outcome for r in check_anatomy(*build())} <= {P, Outcome.NOT_RUN}
