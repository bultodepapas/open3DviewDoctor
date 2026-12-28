"""The parts of the studio that need no Blender. Expected values come from phantom definitions."""

import json
from pathlib import Path

import numpy as np
import pytest
from kit import geometry, marks, words

from trasluz import phantoms
from trasluz.core.coords import lps_mm_to_gltf_m
from trasluz.core.structures import State, Tier
from trasluz.core.volume import save_nifti
from trasluz.export.glb import GlbStructure, QuantizationGrid, write_glb
from trasluz.mesh import TriangleMesh

ROOT = Path(__file__).resolve().parents[2]


# -- geometry ---------------------------------------------------------------------------------

_POINTS = np.array([[0.0, 0, 0], [30, 0, 0], [0, 20, 0], [0, 0, 10]])
_TRIANGLES = np.array([[0, 2, 1], [0, 1, 3], [1, 2, 3], [0, 3, 2]])


@pytest.mark.parametrize("quantized", [False, True])
def test_glb_points_arrive_in_blender_axes(tmp_path, quantized):
    structure = phantoms.chiral_block().table.by_key("block")
    mesh = TriangleMesh(_POINTS + [5.0, -7.0, 11.0], _TRIANGLES)
    item = GlbStructure(structure, mesh, Tier.A, State.CONSISTENT, partial=True)
    path = tmp_path / "model.glb"
    write_glb([item], path, grid=QuantizationGrid.around([mesh]) if quantized else None)
    node = geometry.read_glb(path)["block"]
    # LPS mm (left, back, head) to Blender metres (left, back, head): the same axes, scaled.
    assert node.points == pytest.approx(mesh.points / 1000, abs=1e-6)
    assert node.n_triangles == 4
    assert node.extras["partial"] is True


def test_grid_of_a_label_map_is_placed_like_the_model(tmp_path):
    labels = phantoms.chiral_block(spacing=(1.0, 1.0, 3.0), centre=(12.0, -5.0, 40.0)).labels
    save_nifti(labels, tmp_path / "labels.nii.gz")
    grid = geometry.read_grid(tmp_path / "labels.nii.gz")
    assert grid.shape == labels.data.shape
    assert grid.slice_axis == 2
    index = np.array([[0.0, 0, 0], [3, 5, 7]])
    lps = index @ np.asarray(labels.affine)[:3, :3].T + np.asarray(labels.affine)[:3, 3]
    gltf = lps_mm_to_gltf_m(lps)
    blender = np.stack([gltf[:, 0], -gltf[:, 2], gltf[:, 1]], axis=1)
    assert grid.to_index(blender) == pytest.approx(index, abs=1e-3)


def test_equal_steps_have_no_slice_axis(tmp_path):
    save_nifti(phantoms.chiral_block().labels, tmp_path / "labels.nii.gz")
    assert geometry.read_grid(tmp_path / "labels.nii.gz").slice_axis is None


def test_fingerprint_sees_one_moved_bit_one_triangle_and_the_matrix_but_not_the_order():
    one = ("a", _POINTS.astype("f4"), _TRIANGLES.astype("i4"), np.eye(4, dtype="f4"))
    two = ("b", *one[1:])
    same = geometry.fingerprint([one, two])
    assert geometry.fingerprint([two, one]) == same
    points = one[1].copy()
    points[1, 0] = np.nextafter(points[1, 0], np.float32(99))
    mirror = np.diag([-1, 1, 1, 1]).astype("f4")
    for changed in (
        ("a", points, *one[2:]),
        ("a", one[1], one[2][:, ::-1], one[3]),
        ("a", one[1], one[2], mirror),
        ("c", *one[1:]),
    ):
        assert geometry.fingerprint([changed, two]) != same


def test_offset():
    assert geometry.largest_offset_m(_POINTS, _POINTS + [0, 3, 4]) == pytest.approx(5)
    assert geometry.largest_offset_m(_POINTS, _POINTS[:3]) == float("inf")


# -- letters and scale ------------------------------------------------------------------------


@pytest.mark.parametrize("angle", range(0, 360, 5))
def test_letters_keep_to_the_patients_sides_at_every_angle(angle):
    """The camera goes from the front (0) by the patient's left (90) to the back (180)."""
    a = np.radians(angle)
    toward = np.array([np.sin(a), -np.cos(a), 0.0])
    right = np.cross([0, 0, 1.0], toward)
    left = np.array([1.0, 0, 0])
    letters = dict(marks.side_letters(left @ right, left @ toward, reach=0.45, gap=0.05))
    assert letters
    for letter, side in (("L", left), ("R", -left)):
        if letter in letters:
            assert letters[letter] == pytest.approx(0.45 * (side @ right))
    if len(letters) == 1:  # they would overlap: the one named is the side facing the camera
        (letter,) = letters
        assert (left if letter == "L" else -left) @ toward > 0.9


def test_from_the_front_the_patients_left_is_on_the_right():
    assert dict(marks.side_letters(1.0, 0.0, 0.45, 0.05)) == {"L": 0.45, "R": -0.45}


@pytest.mark.parametrize(("width_mm", "bar"), [(9, 2), (20, 5), (91, 20), (400, 100), (2000, 200)])
def test_scale_bar_length(width_mm, bar):
    assert marks.bar_length_mm(width_mm) == bar


def test_no_scale_bar_for_a_speck():
    with pytest.raises(ValueError):
        marks.bar_length_mm(3)


# -- marks ------------------------------------------------------------------------------------


def _disc(size=200, radius=60):
    rows, cols = np.mgrid[:size, :size]
    return np.hypot(rows - size / 2, cols - size / 2) < radius


def test_contours_are_closed_and_follow_holes():
    mask = _disc()
    mask[90:110, 90:110] = False
    loops = marks.contours(mask)
    assert len(loops) == 2
    for loop in loops:
        assert np.abs(np.diff(loop, axis=0, append=loop[:1])).sum(axis=1).tolist() == [1] * len(
            loop
        )


def test_contours_of_pixels_that_touch_at_a_corner_end():
    mask = np.zeros((6, 6), dtype=bool)
    mask[2, 2] = mask[3, 3] = True
    assert sum(len(loop) for loop in marks.contours(mask)) == 8


def test_boxes_hold_each_number_with_its_margin():
    ids = np.zeros((30, 40), dtype=int)
    ids[5:9, 10:30] = 2
    ids[29, 39] = 4
    assert marks.boxes(ids, 5, margin=2) == {2: np.s_[3:11, 8:32], 4: np.s_[27:32, 37:42]}


def test_dashes_cover_their_share_of_the_edge_and_nothing_else():
    mask = _disc()
    drawn = marks.dashed_outline(mask, 2.0, on=8, off=5)
    edge = marks.outline(mask.astype(int), 6.0)
    assert not (drawn & ~edge).any()
    drawn = marks.dashed_outline(mask, 0.0, on=8, off=5)  # without the round line ends
    angle = np.degrees(np.arctan2(*(np.argwhere(drawn) - 100).T))
    share = np.unique(np.floor(angle)).size / 360
    # One degree is about one pixel here, so a dash of 8 fills 8 or 9 bins of the 13.
    assert 8 / 13 - 0.02 < share < 9 / 13 + 0.02


def test_outline_width():
    ids = np.zeros((20, 40), dtype=int)
    ids[:, 20:] = 3
    assert marks.outline(ids, 2)[10].sum() == 2
    assert marks.outline(ids, 4)[10].sum() == 4


def test_cut_face_needs_both_the_edge_of_the_scan_and_the_right_direction():
    index = np.array([[5, 5, -0.4], [5, 5, -0.4], [5, 5, 3.0], [5, 5, 19.4]])
    normal = np.array([[0, 0, -1.0], [1, 0, 0], [0, 0, 1], [0, 0.05, 0.99]])
    found = marks.on_cut_face(index, normal, (10, 10, 20), 0.6, 10)
    assert found.tolist() == [True, False, False, True]


def test_slice_lines_lie_on_whole_slices_and_thin_out():
    level = np.repeat(np.linspace(0, 4, 401)[:, None], 5, axis=1)  # 100 pixels a slice
    rows = np.nonzero(marks.slice_lines(level, 2, 8)[:, 0] > 0.5)[0]
    assert set(np.round(rows / 100).astype(int)) == {0, 1, 2, 3, 4}
    assert np.abs(rows - np.round(rows / 100) * 100).max() <= 1
    crowded = marks.slice_lines(level * 20, 1, 8)[:, 0]  # 5 pixels a slice: every 2nd is drawn
    assert np.nonzero(crowded > 0.9)[0].tolist() == list(range(0, 401, 10))


def test_colours_round_trip_and_shift_keeps_hue():
    colours = np.array([[0.2, 0.5, 0.9], [0.0, 0.01, 1.0]])
    assert marks.to_srgb(marks.to_linear(colours)) == pytest.approx(colours)
    darker = marks.shift_lightness(colours, -0.2)
    assert (darker <= colours).all()
    assert darker[0] / darker[0].max() == pytest.approx(colours[0] / colours[0].max())
    assert marks.scale_chroma(colours, 0.0).std(axis=1) == pytest.approx([0, 0])
    assert marks.hex_colour("#ff8000") == pytest.approx([1, 128 / 255, 0])


def test_half_size_averages():
    assert marks.half_size(np.arange(16.0).reshape(4, 4, 1))[..., 0].tolist() == [
        [2.5, 4.5],
        [10.5, 12.5],
    ]


# -- words ------------------------------------------------------------------------------------


def test_words_are_the_approved_ones():
    phrases = json.loads(
        (ROOT / "src/trasluz/explain/resources/phrases.json").read_text(encoding="utf-8")
    )
    risks = (ROOT / "docs/risks-and-compliance.md").read_text(encoding="utf-8")
    design = (ROOT / "docs/design.md").read_text(encoding="utf-8")
    assert phrases["state"]["check_with_care"] == words.CHECK_WITH_CARE
    assert phrases["tier"]["B"] == words.TIER_B
    for language in ("en", "es"):
        assert words.NOTICE[language] in risks
        assert words.PARTIAL[language] in design


def test_the_tokens_the_templates_read_exist():
    tokens = json.loads((ROOT / "design/tokens.json").read_text(encoding="utf-8"))
    assert 0 < tokens["scene"]["context_opacity"] < 0.5
    assert tokens["state"]["check_with_care"]["silhouette"]["dash_px"] == [8, 5]
    assert {"cut_face", "cut_edge", "tolerance_voxels", "tolerance_deg"} <= set(tokens["partial"])
    assert {"slice_lines", "stipple", "cut_hatch"} <= set(tokens["pattern"])
    assert tokens["scene"]["light"]["shadows"] is False
