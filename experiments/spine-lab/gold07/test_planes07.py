"""Known synthetic sections, including image edges and acquisition gaps."""

import json

import numpy as np
import pytest
from planes07 import review_planes

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh


def image(axis=0, affine=None):
    data = np.zeros((30, 20, 4), np.uint16)
    data[13:] = 250
    return Volume(data.swapaxes(0, axis), np.eye(4) if affine is None else affine)


def sheet(volume, x, *, axis=0, rows=(2, 18), depth=(0, 4)):
    a, b = rows
    u, v = depth
    points = np.array([[x, a, u], [x, b, u], [x, b, v], [x, a, v]])
    positions = volume.index_to_patient(points[:, [axis, 1 - axis, 2]])
    return TriangleMesh(positions, [[0, 1, 2], [2, 3, 0]])


@pytest.mark.parametrize("axis", [0, 1])
def test_native_steps_have_one_crossing_per_line_and_reversible_gains(axis):
    frame = np.array([[0, -1, 0.2, 20], [1, 0, 0, 31], [0, 0, -3, 52], [0, 0, 0, 1]])
    v = image(axis, frame)
    old, new = (sheet(v, x, axis=axis) for x in (11.5, 12.5))
    out = review_planes(old, new, v, thickness=1)
    json.dumps(out, allow_nan=False)
    assert out["status"] == "ok" and out["coverage"] == 1
    assert (out["planes"], out["samples"]) == (4, 64)
    assert [r["slice"] for r in out["by_plane"]] == [1, 2, 3, 4]
    assert out["edited"] == out["delta"] == 1
    assert out["control_minus"] == out["control_plus"] == out["parent"] == 0
    assert review_planes(new, old, v)["delta"] == -1


def test_equal_plane_weights_despite_different_lengths_and_contrast_direction():
    v = image()
    v.data[12:, :, 0] = 250
    v.data[:, :, 1] = 250 - v.data[:, :, 1]

    def triangle(x):
        return TriangleMesh([[x, 2, 0], [x, 18, 0], [x, 2, 4]], [[0, 1, 2]])

    result = review_planes(triangle(11.5), triangle(12.5), v)
    assert [r["samples"] for r in result["by_plane"]] == [16, 12, 8, 4]
    assert result["delta"] == 0.5


def test_only_pairs_with_all_shifted_controls_inside_field_contribute():
    v = image()
    v.data[5:12, 2:10] = 250

    def surfaces(x):
        near = sheet(v, x - 9, rows=(2, 10))
        far = sheet(v, x, rows=(10, 18))
        return TriangleMesh(
            np.vstack([near.points, far.points]), np.vstack([near.triangles, far.triangles + 4])
        )

    # The old and edited positions both fit. One shifted profile would leave the image.
    reverse = review_planes(surfaces(12.5), surfaces(13.5), v)
    result = review_planes(surfaces(13.5), surfaces(12.5), v)
    assert result["samples"] == reverse["samples"] == 32
    assert result["coverage"] == reverse["coverage"] == 0.5
    assert result["delta"] == -reverse["delta"] == 1


def test_displaced_control_can_outscore_both_models_at_known_offset():
    v = image(affine=np.diag([0.8, 1, 1, 1]))
    result = review_planes(sheet(v, 9.5), sheet(v, 10.5), v)
    assert result["control_plus"] == 1
    assert result["control_minus"] == result["parent"] == result["edited"] == 0


def test_count_missing_rows_and_invalid_planes_against_common_support():
    v = image()
    old, new = (sheet(v, x, rows=(-10, 10)) for x in (11.5, 12.5))
    assert review_planes(old, new, v)["coverage"] == 0.5
    data = v.data.astype(float)
    data[:, :, 2:] = np.nan
    result = review_planes(old, new, v.with_data(data))
    assert result["coverage"] == 0.25 and result["planes"] == 2
    assert result["status"] == "abstain" and result["reason"] == "insufficient_coverage"
    json.dumps(result, allow_nan=False)


def test_no_inferred_sections_or_scores_from_sparse_samples():
    v = image()
    old, new = sheet(v, 11.5), sheet(v, 12.5)
    for a, b, n in [
        (old, old, 0),
        (old, sheet(v, 15), 0),
        (sheet(v, 11.5, depth=(0.2, 0.8)), sheet(v, 12.5, depth=(0.2, 0.8)), 0),
        (sheet(v, 11.5, depth=(0.2, 1.8)), sheet(v, 12.5, depth=(0.2, 1.8)), 1),
        (sheet(v, 11.5, rows=(5, 8)), sheet(v, 12.5, rows=(5, 8)), 0),
    ]:
        out = review_planes(a, b, v, thickness=0.2)
        assert out["status"] == "abstain" and out["planes"] == n
        assert out["reason"] and out["delta"] is None
        json.dumps(out, allow_nan=False)
    v.data.fill(7)
    assert review_planes(old, new, v)["status"] == "abstain"
    v.data[:5] = 250  # An edge outside the changed neighbourhood gives no local support.
    assert review_planes(old, new, v)["reason"] == "no_local_transition"


def test_mismatched_faces_and_overlapping_slabs_are_rejected():
    v = image()
    old, new = sheet(v, 11.5), sheet(v, 12.5)
    with pytest.raises(ValueError, match="topology"):
        review_planes(old, TriangleMesh(new.points, new.triangles[::-1]), v)
    for t in (0, -1, np.nan, 1.1):
        with pytest.raises(ValueError, match="thickness"):
            review_planes(old, new, v, thickness=t)
