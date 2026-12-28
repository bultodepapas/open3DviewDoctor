"""Artificial inverse problems. No model weights or acquisition data required."""

import numpy as np
import pytest
from broad import in_field
from decide import shortlist
from refine import residual
from scipy.special import ndtr
from synthetic import compare, other_medians

from trasluz.core.volume import Volume


@pytest.mark.parametrize("sign", [-1, 1])
@pytest.mark.parametrize("distance", [-0.52, 0.35])
def test_direction_and_inversion_of_interface(sign, distance):
    x = (np.arange(80) - 40) * 0.12
    simulated = np.broadcast_to(ndtr(-x[:, None, None] / 0.36), (80, 45, 3))
    measured = np.broadcast_to(
        22.0 + sign * 100 * ndtr((distance - x[:, None, None]) / 0.36), simulated.shape
    )
    shift, w = residual(
        simulated,
        measured,
        np.array([[40.0, 25.0, 1.0]]),
        np.array([[1.0, 0.0]]),
        (0.12, 0.16, 4.0),
    )
    assert shift[0] == pytest.approx(distance, abs=0.15)
    assert w[0] > 0.3


def test_no_alignment_for_flat_image_or_outside_grid():
    x = np.zeros((60, 40, 2))
    x[30:] = 1.0
    xyz = np.array([[30.0, 22.0, 1.0], [1.0, 2.0, 0.0]])
    normals = np.array([[1.0, 0.0], [1.0, 0.0]])
    shift, w = residual(x, np.zeros_like(x), xyz, normals, (0.3, 0.3, 4.0))
    assert np.all(np.isfinite(shift)) and not w.any()
    assert not residual(x, x, xyz, normals, (0.3, 0.3, 4.0))[1][1]


def test_projected_intensity_excludes_displayed_plane_and_uses_common_band():
    volume = Volume(np.zeros((40, 32, 4), dtype="f"), np.diag([0.5, 0.5, 4.0, 1.0]))
    volume.data[:] = np.array([30.0, 42.0, 80.0, 14.0])
    masks = {"disc": np.zeros(volume.shape, "u1")}
    masks["disc"][10:23, 8:21] = 255
    palette = other_medians(volume.data, masks)
    assert palette["disc"][2] == 30
    volume.data[:, :, 2] = 22
    assert other_medians(volume.data, masks)["disc"][2] == 30
    _, record = compare(volume, [masks, masks], (0, 100), palette, 2)
    assert record["pixels"] > 0
    assert record["Prior"] == record["Final"] == pytest.approx(0.08)


def test_no_gap_credit():
    image = Volume(np.zeros((7, 7, 3)), np.diag([1.0, 1.0, 6.0, 1.0]))
    target = Volume(np.zeros((7, 7, 13)), np.eye(4))
    mask = np.zeros(target.shape, bool)
    mask[2, 2, [0, 3, 6, 9, 12]] = True
    assert in_field(target, image, mask, mask, 4) == {"core_in_slabs": 3, "common_in_slabs": 3}


def test_stopping_rule_rejects_out_of_budget_peak():
    rows = {
        name: {"eligible": allowed, "difference": score}
        for name, allowed, score in [
            ("previous", True, 0.20),
            ("box1", True, 0.238),
            ("box2", True, 0.24),
            ("box3", False, 0.28),
        ]
    }
    assert shortlist(rows) == ["box1", "box2"]
    with pytest.raises(ValueError):
        shortlist({"box3": rows["box3"]})
