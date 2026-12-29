"""Synthetic phantoms only, in native and transformed frames."""

import sys
from pathlib import Path

import numpy as np
import pytest

from trasluz.mesh import TriangleMesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence06 import compare_masks, inside, profile, status

# isort: split

from assemble06 import safe_map, validate_patch
from gaps06 import components, locations
from pose06 import controls, unstable
from release06 import unpack
from repair06 import SERIES, prefer
from viewer06 import raster


def test_slab_gaps_and_fov():
    q = np.array([[3, 2, 0.39], [3, 2, 0.45], [3, 2, -0.1], [6, 2, 0], [3, 2, 1.6], [3, 2, 2]])
    assert inside(q, (6, 6, 2), 0.4).tolist() == [True, False, True, False, False, False]


def test_signal_requires_in_plane_contrast_and_real_slice():
    data = np.zeros((15, 15, 2), "u1")
    data[7:, :, 0] = 100
    view = data, np.eye(4), 0.4, np.ones(3), np.eye(3)[:, :2], 100.0, 1
    pts = np.array([[6.5, 7, z] for z in (0, 0, 0.48, 1, 0)])
    normals = np.eye(3)[[0, 2, 0, 0, 1]]
    cov, ok, edge, _ = profile(view, pts, normals)
    assert cov.tolist() == [True, True, False, True, True]
    assert ok.tolist() == [True, False, False, True, True]
    assert edge.tolist() == [True, False, False, False, False]


def test_mask_disagreement_requires_coverage_and_persistence():
    a = np.zeros((18, 13, 2), "u1")
    b = a.copy()
    a[:8] = 1
    desc = a, np.eye(4), 0.4
    views = {"source": desc, "cross": desc}
    # At the inner field edge the outward pair is still observable. Beyond it neither counts.
    pts = np.array([[7.5, 6, 0], [7.5, 6, 0.5], [0.2, 6, 0], [-0.2, 6, 0]])
    normals = np.tile([1, 0, 0], (4, 1))
    masks = {"native": desc[:2], "other": (b, np.eye(4))}
    assert compare_masks(pts, normals, views, masks, 1).tolist() == [1, 0, 1, 0]
    a[:] = 0
    assert compare_masks(pts, normals, views, masks, 1).tolist() == [2, 0, 0, 0]
    assert not compare_masks(pts, normals, views, masks, None).any()


def test_orientation_and_display_precedence():
    cover = np.array([0, 1, 3, 3, 7, 7, 7], dtype="u1")
    edges = np.array([0, 0, 1, 3, 7, 7, 7], dtype="u1")
    issue = np.arange(7) > 3
    proposal = np.arange(7) == 5
    limit = np.arange(7) >= 5
    np.testing.assert_array_equal(status(cover, edges, issue, proposal, limit), np.arange(7))
    codes = np.zeros((4, 7), "u1")
    codes[:, 2] = [3, 5, 6, 7]
    codes[:, 6] = 3
    assert safe_map(codes, True)[:, 6].tolist() == [4, 3, 4, 3]
    assert (codes[:, 6] == 3).all()


def test_empty_space_checks_are_bounded_and_points_land_inside_components():
    a = np.zeros((18, 14, 9), bool)
    a[1:4, 1:4, 2:5] = True
    b = a.copy()
    b[8:11, 8:11, 3:6] = True
    m = np.zeros_like(a)
    m[15:, 10:, 2:6] = True
    visible = np.ones_like(a)
    visible[1] = False
    regions = locations(a, b, m, visible, [1, 1, 1])
    assert regions["both"].sum() == 18
    assert regions["coronal"].sum() == 27
    assert regions["model"].sum() == 48
    assert not regions["sagittal"].any()
    origin = np.eye(4)
    origin[1, 3] = 4
    assert components(regions["coronal"], origin) == [{"points": 27, "at": [9, 13, 4]}]
    assert not components(regions["both"], origin, minimum=19)
    m[5, 3, 4] = True
    assert not locations(a, b, m, visible, [1, 1, 1])["both"][3, 3, 4]


def test_parity_split_recovers_shift_only_in_misaligned_phantom():
    rng = np.random.default_rng(31)
    sag = rng.normal(size=(65, 20, 10))
    frame = np.eye(4)[[1, 0, 2, 3]]
    side = np.eye(4)[[2, 0, 1, 3]]

    def check(shift):
        a = sag, frame, 0.5, np.ones(3)
        b = np.roll(sag, -shift, axis=0).transpose(2, 1, 0), side, 0.5, np.ones(3)
        return controls(a, b, [5, 32, 9])

    ok = check(0)
    assert ok["available"] and ok["trial"] == 0 and not unstable(ok)
    off = check(4)
    assert off["trial"] == 4 and unstable(off)
    with pytest.raises(ValueError, match="parallel"):
        controls((sag, frame, 0.5, np.ones(3)), (sag, frame, 0.5, np.ones(3)), [5, 32, 9])


def test_patch_requires_repeatable_gain_and_all_contrast_controls():
    def scores():
        return {s: [{"slice": j, "contrast": 0.21} for j in range(3)] for s in SERIES}

    rows = {"keep": [[100, 100]] * 4, "trial": [[80, 104]] * 4}
    scores = {"keep": scores(), "trial": scores()}
    assert prefer(rows, scores, True) == "trial"
    assert prefer(rows, scores, False) == "keep"
    for bad in ([101, 100], [65, 107]):
        assert prefer(dict(rows, trial=rows["trial"][:-1] + [bad]), scores, True) == "keep"
    for weak in ([], [{"slice": 1, "contrast": 0.1}], [{"slice": 1, "contrast": np.nan}]):
        scores["trial"]["stir"] = weak
        assert prefer(rows, scores, True) == "keep"


def test_no_change_outside_proposed_vertices():
    faces = np.array([[0, 1, 2], [1, 0, 3], [1, 3, 2], [0, 2, 3]])
    original = np.array([[0.0, 0, 0], [2, 0, 0], [0, 2, 0], [0, 0, 2]])

    def altered(a, b, order=faces):
        return TriangleMesh(
            original + np.array([[a, 0, 0], [0, b, 0], [0, 0, 0], [0, 0, 0]]), order
        )

    parent = altered(0.45, 0)
    old = altered(0, 0)
    assert validate_patch(altered(0.32, 0), parent, old) == 1
    for bad in (altered(0.32, 0.001), altered(-0.4, 0), altered(0.32, 0, faces[::-1])):
        with pytest.raises(ValueError):
            validate_patch(bad, parent, old)


def test_mask_raster_uses_zero_based_pixel_centres_and_correct_axes():
    data = np.zeros((10, 8, 2), "u1")
    data[5, 3, 1] = 2
    matrix = np.eye(4)
    matrix[:3, 3] = [2, 1, 1]
    blob = raster((data, np.eye(4)), {"matrix": matrix, "size": [5, 4]})
    pixels = np.frombuffer(unpack(blob), "u1").reshape(4, 5)
    assert pixels.sum() == 2 and pixels[2, 3] == 2
