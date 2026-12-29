"""Native steps and closed synthetic solids with known contour changes."""

import json

import numpy as np
import pytest
from compare08 import review_planes

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh


def image(axis=0, affine=None):
    data = np.zeros((30, 20, 4), np.uint16)
    data[13:] = 250
    return Volume(data.swapaxes(0, axis), np.eye(4) if affine is None else affine)


def box(vol, end, *, axis=0, start=6, rows=(2, 18), depth=(0, 4)):
    a, b = rows
    corners = [[x, y, k] for k in depth for x, y in ((start, a), (end, a), (end, b), (start, b))]
    points = vol.index_to_patient(np.array(corners)[:, [axis, 1 - axis, 2]])
    triangles = [[0, 2, 1], [2, 0, 3], [4, 5, 6], [6, 7, 4]]
    for i in range(4):
        j = (i + 1) % 4
        triangles.extend([[i, j, j + 4], [j + 4, i + 4, i]])
    if (vol.determinant < 0) != bool(axis):
        triangles = np.array(triangles)[:, ::-1]
    return TriangleMesh(points, triangles)


def refine(mesh):
    """Split each face three ways and reverse vertex and face order."""
    t = mesh.triangles
    points = np.vstack((mesh.points, mesh.points[t].mean(axis=1)))
    centre = np.arange(len(mesh.points), len(points))
    faces = np.vstack([np.column_stack((t[:, i - 1], t[:, i], centre)) for i in range(3)])
    return TriangleMesh(points[::-1], len(points) - 1 - faces[::-1])


@pytest.mark.parametrize("axis", [0, 1])
def test_native_sections_ignore_tessellation_and_reverse_exactly(axis):
    affine = np.array([[0, -1, 0.2, 20], [1, 0, 0, 31], [0, 0, -3, 52], [0, 0, 0, 1]])
    v = image(axis, affine)
    old, new = (box(v, x, axis=axis) for x in (11.5, 12.5))
    same = review_planes(old, refine(old), v)
    assert same["reason"] == "unchanged" and same["changed"] == same["samples"] == 0
    result = review_planes(old, refine(new), v, thickness=1)
    assert result == review_planes(refine(old), new, v)
    json.dumps(result, allow_nan=False)
    assert result["status"] == "ok" and result["planes"] == result["gains"] == 4
    assert [r["slice"] for r in result["by_plane"]] == [1, 2, 3, 4]
    # 16 changed row exits and two newly introduced column crossings per slice.
    assert result["changed"] == 72 and result["unmatched"] == 8
    assert result["samples"] == 64 and result["coverage"] == 16 / 18
    assert result["parent"] == result["control_minus"] == result["control_plus"] == 0
    assert result["edited"] == result["delta"] == result["delta_upper"] == 1
    assert result["delta_lower"] == pytest.approx(14 / 18)
    reverse = review_planes(refine(new), old, v)
    assert reverse["losses"] == 4 and reverse["delta"] == -1
    assert reverse["coverage"] == result["coverage"]
    assert reverse["delta_upper"] == -result["delta_lower"]


def test_equal_plane_weights_with_unequal_counts_and_reversed_contrast():
    v = image()
    v.data[12:, :, 0] = 250
    v.data[:, :, 1] = 250 - v.data[:, :, 1]
    v.data[:, :, 3] = 0
    v.data[:3, :, 3] = 250

    def taper(end):
        mesh = box(v, end)
        mesh.points[[6, 7], 1] = 6
        return mesh

    out = review_planes(taper(11.5), taper(12.5), v)
    assert [r["samples"] for r in out["by_plane"]] == [16, 13, 10, 7]
    assert [r["delta"] for r in out["by_plane"]] == [-1, 1, 1, 0]
    assert (out["losses"], out["gains"], out["ties"]) == (1, 2, 1)
    assert out["delta"] == 0.25


def test_missing_sections_charge_both_directions_and_can_veto_a_gain():
    v = image()
    old, new = box(v, 11.5), box(v, 12.5, depth=(0, 2))
    for a, b in [(old, new), (new, old)]:
        out = review_planes(a, b, v)
        assert out["reason"] == "insufficient_coverage"
        assert out["abstentions"] == out["planes"] == 2
        assert out["delta"] is out["delta_lower"] is None
        for row in out["by_plane"][2:]:
            assert row["reason"] == "no_pairs" and row["status"] == "abstain"
            assert row["changed"] == row["unmatched"] == 2 * (16 + 6)
            assert row["coverage"] == 0


def test_invalid_signal_and_controls_outside_image_reduce_common_support():
    v = image()
    data = v.data.astype(float)
    data[:, :, 1] = np.nan
    old, new = box(v, 11.5), box(v, 12.5)
    result = review_planes(old, new, v.with_data(data))
    assert result["coverage"] == 48 / 72 and result["abstentions"] == 1
    assert result["by_plane"][1]["reason"] == "invalid_signal"
    assert result["delta_lower"] == pytest.approx(1 / 3)
    json.dumps(result, allow_nan=False)
    # One of the shifted controls falls outside even though the central probes fit.
    a, b = box(v, 3.5, start=1), box(v, 4.5, start=1)
    for x, y in [(a, b), (b, a)]:
        out = review_planes(x, y, v)
        assert out["samples"] == out["coverage"] == 0
        assert out["by_plane"][0]["reason"] == "insufficient_samples"


def test_displaced_control_and_no_local_transition():
    v = image(affine=np.diag([0.8, 1, 1, 1]))
    a, b = box(v, 9.5), box(v, 10.5)
    out = review_planes(a, b, v)
    assert out["control_plus"] == 1
    assert out["control_minus"] == out["edited"] == out["parent"] == 0
    reverse = review_planes(b, a, v)
    assert reverse["status"] == out["status"] == "ok"
    assert reverse["parent_control_plus"] == 1
    assert reverse["delta"] == out["delta"] == 0
    v.data.fill(7)
    assert review_planes(a, b, v)["status"] == "abstain"
    v.data[:3] = 250
    assert review_planes(a, b, v)["reason"] == "no_local_transition"


def test_no_inferred_gaps_or_support_for_sparse_and_large_changes():
    v = image()
    for depth, end, expected_planes, reason in [
        ((0.2, 0.8), 12.5, 0, "no_native_sections"),
        ((0.2, 1.8), 12.5, 1, "insufficient_planes"),
        ((0, 4), 15, 0, "insufficient_planes"),
    ]:
        old, new = (box(v, x, depth=depth) for x in (11.5, end))
        out = review_planes(old, new, v, thickness=0.2)
        assert out["status"] == "abstain" and out["planes"] == expected_planes
        assert out["delta"] is None and out["reason"] == reason
        json.dumps(out, allow_nan=False)


def test_cropped_rows_never_supply_signal_and_unchanged_cropped_contours_cancel():
    v = image()
    old, new = (box(v, x, rows=(-6, 8)) for x in (11.5, 12.5))
    assert review_planes(old, refine(old), v)["changed"] == 0
    clipped = review_planes(old, new, v)
    assert clipped["samples"] == clipped["unmatched"] == 4 * 8
    assert clipped["coverage"] == 0.5
    assert clipped["delta_lower"] == 0
    outside = review_planes(box(v, 11.5, rows=(-1e8, 8)), box(v, 12.5, rows=(-1e8, 8)), v)
    assert outside["status"] == "abstain" and outside["unmatched"] > 0


def test_require_closed_surfaces_and_nonoverlapping_slices():
    v = image()
    old, new = box(v, 11.5), box(v, 12.5)
    with pytest.raises(ValueError, match="closed"):
        review_planes(old, TriangleMesh(new.points, new.triangles[:-1]), v)
    for t in (0, -1, np.nan, 1.1):
        with pytest.raises(ValueError, match="thickness"):
            review_planes(old, new, v, thickness=t)
