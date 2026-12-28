"""The looks without Blender: what a job may ask for, and what the compositing does to a picture."""

import ast
import json
from pathlib import Path

import numpy as np
import pytest
import validate_job as v
from kit import geometry, looks, marks, words
from test_validate_job import job, problems

from trasluz import phantoms
from trasluz.core.coords import lps_mm_to_gltf_m
from trasluz.core.volume import save_nifti

ROOT = Path(__file__).resolve().parents[2]
TOKENS = json.loads((ROOT / "design/tokens.json").read_text(encoding="utf-8"))
PRESETS = {k: p for k, p in TOKENS["look"]["preset"].items() if k[0] != "$"}


# -- the job ----------------------------------------------------------------------------------


def test_a_look_is_chosen_by_name_and_the_rest_has_defaults():
    full = v.check(job("look", look="atlas"))
    assert (full["views"], full["focus"], full["marks"]) == (["anterior_left"], [], "words")
    assert full["theme"] is None  # the theme the look was made for
    assert v.check(job("look", look="lantern", focus=["vertebrae_L3"]))["focus"] == ["vertebrae_L3"]
    assert v.check(job("look", look="cutaway", image="/data/scan.nii.gz"))["image"]


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"look": "red_alert"},
        {"look": ["atlas"]},
        {"look": "atlas", "views": ["front"]},
        {"look": "atlas", "views": []},
        {"look": "atlas", "marks": "none"},
        {"look": "atlas", "focus": ["vertebrae_L3"]},
        {"look": "lantern"},
        {"look": "lantern", "focus": ["a"], "hide": ["a"]},
        {"look": "atlas", "image": "/data/scan.nii.gz"},
        {"look": "cutaway", "image": "/data/scan.png"},
        {"look": "atlas", "colour": "#ff0000"},
        {"look": "atlas", "glow": 2},
        {"look": "atlas", "caption": "x"},
    ],
)
def test_what_a_look_refuses(changes):
    assert problems(job("look", **changes))


@pytest.mark.parametrize("template", ["still", "turntable", "context"])
def test_the_other_templates_know_nothing_of_looks(template):
    assert any("look" in p for p in problems(job(template, look="atlas")))


def test_an_image_that_is_not_there_is_named(tmp_path):
    model = tmp_path / "model.glb"
    model.write_bytes(b"model")
    asked = job(
        "look", look="cutaway", model=str(model), model_sha256=v.sha256(model),
        out_dir=str(tmp_path / "out"), image=str(tmp_path / "scan.nii.gz"),
    )  # fmt: skip
    with pytest.raises(v.JobError) as caught:
        v.check_files(v.check(asked))
    assert [p.split(":")[0] for p in caught.value.problems] == ["image"]


# -- presets and words ------------------------------------------------------------------------


def test_every_look_a_job_may_name_is_a_preset_with_words_that_exist():
    assert set(v.LOOKS) == set(PRESETS)
    for name, preset in PRESETS.items():
        assert preset.get("says") is None or preset["says"] in words.LOOK, name
    said = {p.get("says") for p in PRESETS.values()} | {"cut_open_plain"}
    assert set(words.LOOK) <= said


def test_the_validator_and_the_scene_know_the_same_oblique_views():
    tree = ast.parse((ROOT / "studio/kit/scene.py").read_text(encoding="utf-8"))
    (views,) = (
        n.value for n in tree.body
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "OBLIQUE"
    )  # fmt: skip
    # The first number: towards the back or the front. The second: towards the patient's left.
    side = {"anterior": -1, "posterior": 1, "left": 1, "right": -1}
    found = ast.literal_eval(views)
    assert found == {k: tuple(side[w] for w in k.split("_")) for k in v.OBLIQUE_VIEWS}


def test_the_new_words_are_listed_and_the_tiers_are_the_approved_ones():
    phrases = json.loads(
        (ROOT / "src/trasluz/explain/resources/phrases.json").read_text(encoding="utf-8")
    )
    design = (ROOT / "docs/design.md").read_text(encoding="utf-8")
    assert {k: phrases["tier"][k] for k in "ABCD"} == words.TIER
    for said in (*words.LOOK.values(), words.INFERRED):
        assert said["en"] in design and said["es"] in design


# -- structures -------------------------------------------------------------------------------


def test_parts_levels_and_regions():
    assert looks.part_of("vertebrae_L3", TOKENS) == "bone"
    assert looks.part_of("intervertebral_disc_L3_L4", TOKENS) == "disc"
    assert looks.part_of("vertebrae_L5__beyond", TOKENS) == "bone"  # a separate part by the AI
    assert looks.part_of("iliopsoas_left__beyond", TOKENS) == "muscle"
    assert looks.level_of("vertebrae_L5__beyond") is None
    assert looks.part_of("spinal_canal", TOKENS) == "canal"
    assert looks.part_of("spinal_cord", TOKENS) == "cord"
    assert looks.part_of("iliopsoas_left", TOKENS) == "muscle"
    assert looks.part_of("aorta", TOKENS) == "vessel"
    assert looks.level_of("vertebrae_T12") == "T12"
    assert looks.level_of("intervertebral_disc_T12_L1") is None
    assert looks.region_of("vertebrae_C2") == "cervical"
    assert looks.region_of("sacrum") == "sacral"
    assert looks.region_of("aorta") is None


def test_neighbouring_levels_differ_and_what_is_no_bone_is_grey():
    names = ["vertebrae_L1", "vertebrae_L2", "vertebrae_T12", "aorta"]
    found = looks.level_colours(names, TOKENS)
    assert not np.allclose(found["vertebrae_L1"], found["vertebrae_L2"])
    grey = marks.to_srgb(found["aorta"])
    assert grey.max() - grey.min() < 0.06


def test_names_beside_the_column_keep_their_order_and_their_distance():
    places = [0.0, 0.1, 0.12, 0.13, 1.0]
    found = looks.spread(places, 0.1)
    assert (np.diff(found) >= 0.1 - 1e-9).all()
    assert found[0] <= 0.0 + 1e-9 and found[-1] == pytest.approx(1.0)
    assert looks.spread([3.0, 1.0], 0.5).tolist() == [3.0, 1.0]


def test_phrases_stand_in_columns_that_fit_and_do_not_meet():
    said = [c * n for c, n in zip("abcdefg", (24, 32, 18, 30, 24, 25, 33), strict=True)]
    rows, starts, size = looks.in_columns(said, 1.0, 0.012)
    assert [p for row in rows for p in row] == said and len(rows) > 1
    for row in rows:
        ends = [x + 0.52 * size * len(p) for x, p in zip(starts, row, strict=False)]
        assert all(end < x for end, x in zip(ends, starts[1:], strict=False))
        assert starts[0] >= -0.5 and ends[-1] <= 0.5
    # A little smaller rather than a third row.
    five = [c * 26 for c in "abcde"]
    rows, _, small = looks.in_columns(five, 0.9, 0.025)
    assert len(rows) == 3 and small < 0.025
    rows, _, small = looks.in_columns(five, 1.05, 0.025)
    assert len(rows) == 2 and small == pytest.approx(0.023)
    assert looks.in_columns(said[:1], 1.0, 0.012) == ([said[:1]], [0.0], 0.012)


def test_dots_are_dots():
    drawn = marks.dots((140, 140), 7, 3.6)
    assert 0.12 < drawn.mean() < 0.3 and drawn.max() == 1 and drawn.min() == 0
    assert not (drawn[3] == drawn[10]).all(), "the rows are not moved against each other"


def test_parts_are_lifted_in_order_and_the_middle_one_stays():
    lift = looks.apart({"b": 2.0, "c": 3.0, "a": 1.0}, 0.01)
    assert lift == pytest.approx({"a": -0.01, "b": 0.0, "c": 0.01})


def test_touching_is_judged_on_the_surfaces():
    square = np.stack(np.meshgrid(np.arange(20.0), np.arange(20.0), [0.0]), -1).reshape(-1, 3)
    assert looks.touches(square, square + [0, 0, 2], 3)
    assert not looks.touches(square, square + [0, 0, 4], 3)


# -- compositing ------------------------------------------------------------------------------


def flat(colour, cover, depth, shape=(4, 4)):
    full = [np.full(shape, x, dtype=np.float32) for x in (cover, depth)]
    return looks.Layer(np.broadcast_to(np.float32(colour), (*shape, 3)), *full)


def test_the_nearest_layer_is_on_top_whatever_the_order_given():
    near, far = flat((1, 0, 0), 0.5, 1.0), flat((0, 1, 0), 1.0, 2.0)
    ground = np.ones((4, 4, 3), np.float32)
    for order in ([near, far], [far, near]):
        assert looks.join(order, ground)[0, 0] == pytest.approx([0.5, 0.5, 0.0])
    # Per pixel, not per layer: where the red one is farther, the solid green one hides it.
    near.depth[0, 0] = 3.0
    assert looks.join([near, far], ground)[0, 0] == pytest.approx([0, 1, 0])
    assert looks.join([], ground) == pytest.approx(ground)


def test_a_shell_is_clear_in_the_middle_and_firm_at_its_edge():
    finish = TOKENS["look"]["finish"]["glass"]
    cover = looks.shell_cover(np.array([1.0, 0.5, 0.0, -1.0]), finish)
    assert cover[0] == pytest.approx(finish["face"]) == cover[3]
    assert cover[2] == pytest.approx(finish["rim"])
    assert cover[0] < cover[1] < cover[2]


@pytest.mark.parametrize("radius", [2, 9, 40])
def test_a_blur_keeps_the_light_and_the_middle(radius):
    picture = np.zeros((401, 401, 1), np.float32)
    picture[190:211, 190:211] = 1
    soft = looks.blur(picture, radius)
    assert soft.sum() == pytest.approx(picture.sum(), rel=0.01)
    rows, cols = np.mgrid[:401, :401]
    assert (soft[..., 0] * rows).sum() / soft.sum() == pytest.approx(200, abs=1)
    assert (soft[..., 0] * cols).sum() / soft.sum() == pytest.approx(200, abs=1)


def test_the_tone_curve_keeps_middle_greys_in_order_and_stays_below_one():
    greys = np.linspace(0, 8, 200)[:, None] * np.ones(3)
    out = looks.neutral(greys)[:, 0]
    assert (np.diff(out) >= -1e-9).all() and out.max() < 1


def test_softened_light_moves_no_point_and_keeps_directions_of_length_one():
    points = np.random.default_rng(0).normal(size=(50, 3)).astype(np.float32) / 1000
    corners = np.random.default_rng(1).integers(0, 50, (80, 3))
    before = points.copy()
    normals = looks.soft_normals(points, corners, {"soften_mm": 4, "max_rounds": 30})
    assert (points == before).all()
    length = np.linalg.norm(normals, axis=1)
    assert np.isclose(length[np.isin(np.arange(50), corners)], 1, atol=1e-5).all()


# -- the scan's own image ---------------------------------------------------------------------


def test_the_image_on_a_cut_is_read_where_the_model_lies(tmp_path):
    phantom = phantoms.chiral_block(spacing=(1.0, 1.0, 3.0), centre=(12.0, -5.0, 40.0))
    save_nifti(phantom.image, tmp_path / "image.nii.gz")
    image = geometry.read_image(tmp_path / "image.nii.gz")
    data, affine = np.asarray(phantom.image.data, float), np.asarray(phantom.image.affine)
    index = np.argwhere(np.ones(data.shape))[::97]
    gltf = lps_mm_to_gltf_m(index @ affine[:3, :3].T + affine[:3, 3])
    places = np.stack([gltf[:, 0], -gltf[:, 2], gltf[:, 1]], axis=1)
    grey, covered = image.grey(places)
    assert covered.all()
    values = data[tuple(index.T)]
    low, high = values.min(), values.max()
    assert grey[values == low].max() < grey[values == high].min()
    _, covered = image.grey(places + [10.0, 0, 0])
    assert not covered.any()


def test_two_models_a_second_file_and_a_close_view_are_asked_for_by_name():
    other = {"other_model": "/data/b.glb", "other_model_sha256": "0" * 64}
    full = v.check(job("compare", **other))
    assert (full["views"], full["close"], full["run"], full["more"]) == (["left"], [], None, None)
    assert v.check(job("compare", **other, run=1, other_run=1, other_agent_version=2))
    assert full["titled"] == "by_run" and v.check(job("compare", **other, titled="before_and_now"))
    more = {"more": "/data/more.glb", "more_sha256": "0" * 64}
    assert v.check(job("look", look="clay", close=["vertebrae_L3"], **more))["close"]


@pytest.mark.parametrize(
    ("template", "changes"),
    [
        ("compare", {}),
        ("compare", {"other_model": "/data/b.glb"}),
        ("compare", {"other_model": "b.glb", "other_model_sha256": "0" * 64}),
        ("compare", {"other_model": "/b.glb", "other_model_sha256": "0" * 64, "run": 0}),
        ("compare", {"other_model": "/b.glb", "other_model_sha256": "0" * 64, "title": "Better"}),
        ("compare", {"other_model": "/b.glb", "other_model_sha256": "0" * 64, "titled": "Better"}),
        ("compare", {"other_model": "/b.glb", "other_model_sha256": "0" * 64, "scale_mm": 1}),
        ("look", {"look": "clay", "more": "/data/more.glb"}),
        ("look", {"look": "clay", "close": ["a"], "hide": ["a"]}),
        ("look", {"look": "layers", "close": ["a"]}),
        ("context", {"focus": ["a"], "close": ["a"]}),
    ],
)
def test_what_they_refuse(template, changes):
    assert problems(job(template, **changes))


def test_the_words_beside_a_part_and_the_numbers_of_a_comparison_exist_twice():
    for said in (*words.KIND.values(), words.ONLY_ILLUSTRATION, *words.COMPARE.values()):
        assert said["en"] and said["es"] and said["en"].count("{") == said["es"].count("{")


# -- slits ---------------------------------------------------------------------------------


def _rim(wide):
    """A bone above a disc, seen from the side, with a slit of ``wide`` pixels between them that
    shows what lies 10 mm behind. Depth in metres."""
    depth = np.full((60, 40), 0.100, np.float32)
    depth[30 : 30 + wide] = 0.110
    bone, disc = np.zeros((60, 40), bool), np.zeros((60, 40), bool)
    bone[:30], disc[30 + wide :] = True, True
    return depth, disc, bone


def test_a_slit_between_disc_and_vertebra_takes_what_is_beside_it():
    depth, disc, bone = _rim(3)
    rows, cols, from_rows, from_cols = looks.slits(depth, disc, bone, 2, 0.0015)
    assert set(rows) == {30, 31, 32} and len(rows) == 3 * 40
    assert not (set(from_rows) & {30, 31, 32}) and np.abs(from_rows - rows).max() <= 2
    assert (from_cols == cols).all()


def test_a_wide_gap_and_a_gap_between_two_vertebrae_stay_open():
    depth, disc, bone = _rim(9)
    assert len(looks.slits(depth, disc, bone, 2, 0.0015)[0]) == 0
    depth, disc, bone = _rim(3)
    assert len(looks.slits(depth, np.zeros_like(disc), bone | disc, 2, 0.0015)[0]) == 0


def test_a_step_from_a_near_to_a_far_surface_is_no_slit():
    depth, disc, bone = _rim(3)
    depth[30:] = 0.110  # the disc lies farther back, with nothing between
    disc[30:33] = True
    assert len(looks.slits(depth, disc, bone, 2, 0.0015)[0]) == 0
