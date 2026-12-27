"""All data are invented. Check sign, independence, motion and tie rules."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fit import alternatives, reconcile
from select_v5 import shortlist
from simulate import anatomical_order

from trasluz.core.volume import Volume


def observations():
    return np.array([[0.0, 0, 0, 1, 0, 0, 0.3, 1], [0.2, 0.5, 0, 1, 0, 0, -0.3, 1]])


def test_veto_and_history():
    r = observations()
    options, state, _ = alternatives(
        r, np.array(["A", "A"]), np.array(["sag", "ax"]), np.array([0.3, 0.4])
    )
    np.testing.assert_array_equal(state, [-1, -1])
    assert not options["strict"][:, 7].any()
    assert not options["consensus"][:, 7].any()
    np.testing.assert_allclose(options["retreat"][:, 6], [-0.18, -0.24])
    assert (options["retreat"][:, 7] > 0).all()
    np.testing.assert_array_equal(options["continue"], observations())


@pytest.mark.parametrize("exclude", ["same", "far", "normal", "label"])
def test_unrelated_samples_cannot_veto(exclude):
    r = observations()
    labels = np.array(["A", "A"])
    series = np.array(["A", "B"])
    if exclude == "same":
        series[1] = "A"
    if exclude == "far":
        r[1, 2] = 4
    if exclude == "normal":
        r[1, 3] = -1
    if exclude == "label":
        labels[1] = "B"
    state, _, weight = reconcile(r, labels, series)
    assert not state.any() and not weight.any()


def test_agree():
    r = observations()
    r[1, 6] = 0.2
    choices, state, _ = alternatives(r, np.array(["A", "A"]), np.array(["sag", "ax"]))
    np.testing.assert_array_equal(state, [1, 1])
    np.testing.assert_allclose(choices["strict"][:, 6], [0.265, 0.235])


def test_shortlist_rejects_physical_failures():
    assert shortlist(
        {
            "bad": {"eligible": False, "difference": 0.9},
            "a": {"eligible": True, "difference": 0.3},
            "b": {"eligible": True, "difference": 0.298},
            "c": {"eligible": True, "difference": 0.297},
        }
    ) == ["a", "b"]
    with pytest.raises(ValueError):
        shortlist({})


def test_orthogonal_order_conserves_physical_points():
    a = np.eye(4)
    a[:3, :3] = [[0, 0, -0.9], [0.7, 0, 0], [0, 0.8, 0]]
    a[:3, 3] = [9.0, -21.0, 13.0]
    vol = Volume(np.arange(60).reshape(3, 4, 5), a)
    checked = anatomical_order(vol)
    assert checked.shape == (5, 3, 4)
    assert checked.data[4, 1, 3] == vol.data[1, 3, 4]
    np.testing.assert_allclose(checked.index_to_patient([4, 1, 3]), vol.index_to_patient([1, 3, 4]))


def test_partial_volume_beyond_geometric_section():
    from audit import compare_slabs

    core = np.array([0.0, 0.25, 0.5, 1.0])
    slab = np.array([0.25, 0.1, 0.5, 0.9])
    assert compare_slabs(core, slab)["outside_centre"] == pytest.approx(0.35 / 1.75)
    assert compare_slabs(core, np.zeros_like(slab))["outside_centre"] is None
    with pytest.raises(ValueError):
        compare_slabs(core, slab[:-1])
