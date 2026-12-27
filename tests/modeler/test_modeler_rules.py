"""The acceptance table at its limits: one value just inside, one just outside, for every number."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from trasluz.core.structures import State, Tier, lowest_tier
from trasluz.explain.phrases import find_terms, load, words
from trasluz.modeler import phrases, rules
from trasluz.modeler.workspace import StepRefused, checked, operations

SURFACE = {
    "pixel_mm": 0.8, "interval_mm": 4.0, "thin": False, "triangles": 10_000,
    "watertight": True, "faces_outward": True, "crossing_triangles": 0,
    "own_share": 0.99, "other_share": 0.01, "agreement": 0.98, "agreement_mirrored": 0.7,
    "pieces_lost": 0, "pieces_added": 0,
}  # fmt: skip
BRIDGE = {**SURFACE, "gaps": 1}
GHOST = {"pixel_mm": 0.8, "cut_by_scan": True}
START = {"surface": SURFACE, "estimate": SURFACE, "bridge": BRIDGE, "ghost": GHOST}
GOOD = {"surface": "measured", "estimate": "modelled", "bridge": "modelled", "ghost": "illustration"}


def numbers(role, **changed):
    base = {**START[role], "change_max_mm": 0.0}
    base |= {c.number: 0.0 for c in rules.checks(base, role)}
    return base | changed


def judge(role, n, tier=Tier.B, state=State.CONSISTENT, **more):
    part = "main" if role in ("surface", "estimate") else "extra"
    return rules.judge("x", part, role, n, tier=tier, state=state, **more)


LIMITS = [
    (role, c.number, c.reason, kind, limit)
    for role in START
    for c in rules.checks(numbers(role), role)
    for kind, limit in (("keep", c.keep), ("show", c.show))
    if limit is not None and not (role == "estimate" and kind == "keep")
]


@pytest.mark.parametrize(("role", "number", "reason", "kind", "limit"), LIMITS)
def test_every_limit_just_inside_and_just_outside(role, number, reason, kind, limit):
    sign = -1 if number.endswith("_pct") else 1
    inside = judge(role, numbers(role, **{number: sign * limit * 0.999}))
    outside = judge(role, numbers(role, **{number: sign * limit * 1.001}))
    if kind == "keep":
        assert inside.decision == "measured"
        assert (outside.decision, outside.reasons) == ("modelled", [reason])
    else:
        assert inside.decision != "rejected"
        assert outside.decision == "rejected" and reason in outside.reasons


def test_the_numbers_of_the_table_are_these():
    """A change of a limit is a decision: it must be made here too, and in docs/modeller.md."""
    assert rules.KEEP == {
        "volume_pct": 2.0, "volume_thin_pct": 5.0, "label_p95_voxels": 1.0, "label_max_voxels": 2.0,
        "outline_p95_px": 1.0, "new_px": 0.6, "alone_px": 1.0, "shift_in_slice_px": 0.25,
        "shift_across_intervals": 0.1, "change_px": 2.0, "change_intervals": 0.5,
    }  # fmt: skip
    assert rules.MODELLED == {
        "volume_pct": 25.0, "surface_px": 1.5, "estimate_px": 2.0, "voxel_depth_px": 2.0, "alone_px": 2.0,
        "shift_in_slice_px": 0.5, "shift_across_intervals": 0.25, "crossing_share_pct": 0.1,
        "bridge_gap_intervals": 3.0, "bridge_stray_px": 1.0,
    }  # fmt: skip
    assert rules.GHOST == {"inside_scan_mm": 0.05, "outside_face_px": 0.5, "length_mm": 40.0}


@pytest.mark.parametrize("role", START)
def test_what_was_not_measured_does_not_pass(role):
    for c in rules.checks(numbers(role), role):
        n = numbers(role)
        del n[c.number]
        if c.number == "change_max_mm":
            continue  # absent only for the measured surface itself
        assert judge(role, n).decision != GOOD[role] or c.show is None, c.number


@pytest.mark.parametrize("role", START)
def test_the_best_each_kind_of_part_can_be(role):
    v = judge(role, numbers(role))
    assert v.decision == GOOD[role]
    if role == "surface":
        assert (v.tier, v.state, v.modelled_by_ai) == (Tier.B, State.CONSISTENT, False)
    else:
        assert v.tier is (Tier.D if role == "ghost" else Tier.C)
        assert v.state is State.CARE and v.modelled_by_ai


@pytest.mark.parametrize("tier", Tier)
@pytest.mark.parametrize("state", State)
@pytest.mark.parametrize("role", START)
def test_nothing_is_ever_raised(role, state, tier):
    v = judge(role, numbers(role), tier, state)
    assert lowest_tier(v.tier, tier) is v.tier
    order = [State.CONSISTENT, State.CARE, State.NOT_RELIABLE]
    assert order.index(v.state) >= order.index(state)


@pytest.mark.parametrize(
    ("changed", "reason"),
    [
        ({"watertight": False}, "not_closed"),
        ({"faces_outward": False}, "inside_out"),
        ({"crossing_triangles": 11}, "crosses_itself"),
        ({"other_share": 1.0}, "another_structure"),
        ({"agreement_mirrored": 0.995}, "mirrored"),
        ({"pieces_lost": 1}, "piece_lost"),
        ({"pieces_added": 1}, "piece_added"),
    ],
)
def test_faults_that_no_surface_may_have(changed, reason):
    v = judge("surface", numbers("surface", **changed))
    assert v.decision == "rejected" and v.reasons == [reason]


def test_a_caution_lowers_the_state_only():
    v = judge("surface", numbers("surface"), cautions=["weaker_image_edge"])
    assert (v.decision, v.tier, v.state) == ("measured", Tier.B, State.CARE)


# -- what a change is good for, and where an auditor should look ----------------


def test_a_gain_is_something_a_script_measured():
    def gains(held_out=None, role="surface", **changed):
        return rules.gains(judge(role, numbers(role, **changed)), held_out)

    assert gains() == [] and gains(roughness_deg=10.0) == []  # nothing to compare with
    assert gains(roughness_deg=9.6, roughness_deg_measured=10.0) == []
    assert gains(roughness_deg=9.4, roughness_deg_measured=10.0) == ["smoother"]
    assert gains(roughness_deg=12.0, roughness_deg_measured=10.0) == []
    assert gains((0.98, 1.0)) == [] and gains((0.96, 1.0)) == ["predicts_better"]
    assert gains(crossing_triangles=0, crossing_triangles_measured=4) == ["fewer_crossings"]
    assert gains(triangles=8900, triangles_measured=10_000) == ["fewer_triangles"]
    assert gains(triangles=9100, triangles_measured=10_000) == []
    assert gains(role="bridge") == ["joins_pieces"] and gains(role="ghost") == []
    # A part that is not used has no gain, however smooth it is.
    assert gains(added_max_px=9.0, roughness_deg=1.0, roughness_deg_measured=10.0) == []


def test_the_signs_are_the_conditions_of_the_reasons():
    def signs(role="surface", gained=("smoother",), pieces=1, **changed):
        return rules.signs(judge(role, numbers(role, **changed)), list(gained), pieces)

    assert signs() == [] and signs(gained=()) == ["no_benefit"]
    keep, show = rules.KEEP["alone_px"], rules.MODELLED["alone_px"]
    assert signs(change_alone_px=0.89 * keep, changed_area_pct=5.0) == []
    assert signs(change_alone_px=0.91 * keep, changed_area_pct=5.0) == ["close_to_limit"]
    # What is modelled already broke the first limit; for it the second one counts.
    modelled = signs(change_alone_px=1.2 * keep, changed_area_pct=5.0, pieces=2)
    assert modelled == [] and 1.2 * keep < 0.9 * show
    assert signs(change_alone_px=1.2 * keep, changed_area_pct=5.0) == ["too_much_modelled"]
    small = rules.SIGN["one_place_area_pct"]
    assert signs(change_alone_px=0.6, changed_area_pct=small) == ["looks_like_local_change"]
    assert signs(change_alone_px=0.6, changed_area_pct=1.1 * small) == []
    assert signs(change_alone_px=0.3, changed_area_pct=small) == []
    assert signs("bridge", gap_empty_slices=0) == []
    assert signs("bridge", gap_empty_slices=1) == ["doubtful_join"]
    assert signs("ghost", gained=()) == []
    assert signs(added_max_px=9.0) == []  # rejected already


# -- the wording ---------------------------------------------------------------


def test_every_code_has_a_sentence_in_both_languages():
    source = (rules.__file__, checked.__code__.co_filename)
    text = "".join(Path(p).read_text(encoding="utf-8") for p in source)
    used = {c.reason for r in START for c in rules.checks(numbers(r), r)}
    used |= set(re.findall(r'\["(\w+)"\]', text)) & set(phrases.codes("reason"))
    assert used <= set(phrases.codes("reason"))
    refusals = set(re.findall(r'StepRefused\(\s*"(\w+)"', text))
    assert refusals and refusals <= set(phrases.codes("step"))
    assert {c.number for r in START for c in rules.checks(numbers(r), r)} <= set(
        phrases.codes("number")
    )
    assert {*rules.GAIN} and set(re.findall(r'found.append\("(\w+)"\)', text)) <= {
        *phrases.codes("gain"), *phrases.codes("audit_reason"), *phrases.codes("reason")
    }  # fmt: skip
    for section, entries in phrases._load().items():
        if section != "_review":
            for code, said in entries.items():
                assert set(said) == {"en", "es"} and all(said.values()), (section, code)
                assert said["en"] != said["es"] and said["en"].endswith("."), (section, code)


def test_no_sentence_names_or_hints_at_disease():
    categories = load("forbidden_terms.json")["categories"]
    for section, entries in phrases._load().items():
        if section == "_review":
            continue
        for code, said in entries.items():
            for category in ("disease", "normality", "reassurance_or_alarm"):
                for language in ("en", "es"):
                    found = find_terms(categories[category][language], words(said[language]))
                    assert not found, (section, code, found)


# -- the list of operations ----------------------------------------------------


def test_a_call_is_checked_against_the_catalogue():
    filled = checked([{"name": "rebuild", "parameters": {"reach": 1}}])[0]["parameters"]
    assert filled["reach"] == 1 and filled["curve"] == 1.0 and len(filled) == 8
    for bad in ({"reach": 9}, {"reach": "1"}, {"reach": True}, {"speed": 1}):
        with pytest.raises(StepRefused) as error:
            checked([{"name": "rebuild", "parameters": bad}])
        assert error.value.code == "bad_parameter"
    with pytest.raises(StepRefused) as error:
        checked([{"name": "polish"}])
    assert error.value.code == "unknown_operation"


def test_the_workshop_checks_the_same_ranges():
    from modeler import operations as library

    assert operations() == library.CATALOGUE
    assert set(library.NUMPY_OPERATIONS) == {n for n, o in operations().items() if not o["needs_blender"]}
    for name, rule in operations().items():
        assert library.check_parameters(name, {}) == checked([{"name": name}])[0]["parameters"]
        for p, r in rule["parameters"].items():
            if r["type"] != "choice":
                with pytest.raises(library.Refused):
                    library.check_parameters(name, {p: r["high"] + 1})
