"""The acceptance table at its limits: one value just inside, one just outside, for every number."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from trasluz.core.structures import State, Tier, lowest_tier
from trasluz.explain.phrases import find_terms, load, words
from trasluz.modeler import phrases, rules
from trasluz.modeler.records import Basis, HeldOut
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


# -- inferred parts: a table for each thing that a part can rest on --------------

INFERRED = {
    "pixel_mm": 0.8, "interval_mm": 4.0, "triangles": 1000, "watertight": True, "faces_outward": True,
    "crossing_triangles": 0, "shells": 1, "slices_cut": 3, "bases_asked": 2, "other_unlike": 0.0,
}  # fmt: skip


def inferred(basis, **changed):
    base = {**INFERRED, "basis": basis} | {k: v for k, v in changed.items() if k in INFERRED}
    return base | {c.number: 0.0 for c in rules.checks(base, "inferred")} | changed


INFERRED_LIMITS = [
    (basis, asked, c)
    for basis in rules.INFERRED_BY
    for asked in (0, 1, 2)
    for c in rules.checks(inferred(basis, bases_asked=asked), "inferred")
]


@pytest.mark.parametrize(("basis", "asked", "check"), INFERRED_LIMITS)
def test_every_limit_of_an_inferred_part_just_inside_and_just_outside(basis, asked, check):
    def of(share):
        n = inferred(basis, bases_asked=asked, **{check.number: share * check.show})
        return judge("inferred", n)

    assert (of(0.999).decision, of(0.999).reasons) == ("inferred", [basis])
    assert (of(1.001).decision, of(1.001).reasons) == ("rejected", [check.reason])


def test_the_numbers_of_the_table_for_inferred_parts_are_these():
    assert rules.INFERRED == {
        "gap_to_own_mm": 0.05, "into_own_mm": 1.5, "into_other_px": 1.0, "on_other_pct": 2.0,
        "outside_images_mm": 0.05, "already_inferred_pct": 10.0, "all_inferred_pct": 30.0,
        "unlike": 0.8, "unlike_alone": 0.65, "other_unlike": 0.8,
        "first_disagrees_pct": 50.0, "second_disagrees_pct": 75.0,
    }  # fmt: skip
    assert rules.INFERRED_BY == {
        "reference_shape": {"volume_share_pct": 20.0, "reach_mm": 40.0, "residual_mm": 2.5},
        "symmetry": {"volume_share_pct": 15.0, "reach_mm": 30.0, "residual_mm": 1.0},
        "neighbour": {"volume_share_pct": 15.0, "reach_mm": 25.0, "residual_mm": 1.5},
        "drawn": {"volume_share_pct": 10.0, "reach_mm": 15.0},
    }


@pytest.mark.parametrize("basis", rules.INFERRED_BY)
def test_an_inferred_part_is_never_more_than_that(basis):
    """Nothing in its favour changes its kind, its tier or its state."""
    v = judge("inferred", inferred(basis, other_outline_pct=100.0), Tier.A)
    assert (v.decision, v.tier, v.state) == ("inferred", Tier.D, State.CARE)
    assert v.modelled_by_ai and v.reasons == [basis, "outlined_in_another_series"]
    for c in rules.checks(inferred(basis), "inferred"):
        n = inferred(basis)
        del n[c.number]
        if c.number != "other_unlike":  # there only when another series covers the part
            assert judge("inferred", n).decision == "rejected", c.number


def test_an_inferred_part_needs_somebody_to_speak_for_it():
    assert judge("inferred", inferred("drawn", slices_cut=0)).decision == "inferred"
    assert judge("inferred", inferred("drawn", bases_asked=0)).decision == "inferred"
    v = judge("inferred", inferred("drawn", slices_cut=0, bases_asked=0))
    assert v.reasons == ["nothing_supports_it"]
    assert rules.weak_points({"slices_cut": 0, "bases_asked": 1}) == ["images_silent", "one_other_basis"]
    assert rules.weak_points({"slices_cut": 2, "bases_asked": 0}) == ["no_other_basis"]


def test_a_script_ends_what_a_part_rested_on():
    basis = Basis(kind="symmetry", residual_mm=0.4, agrees={"above": 80.0})
    assert rules.basis_of(basis, ["infer_symmetry", "smooth"]) == basis
    changed = rules.basis_of(basis, ["infer_symmetry", "script"])
    assert (changed.kind, changed.residual_mm, changed.agrees) == ("drawn", None, {"above": 80.0})


def test_the_signs_of_an_inferred_part():
    def signs(basis, cautions=(), **changed):
        v = judge("inferred", inferred(basis, **changed), cautions=list(cautions))
        return rules.signs(v, [], 1)

    assert signs("symmetry") == [] and signs("drawn") == ["drawn_without_reference"]
    assert signs("symmetry", ["images_silent"]) == ["images_say_little"]
    assert signs("symmetry", unlike=0.75) == ["close_to_limit"]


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
    used |= {c.reason for _, _, c in INFERRED_LIMITS} | {*rules.INFERRED_BY}
    used |= set(re.findall(r'\["(\w+)"\]', text)) & set(phrases.codes("reason"))
    assert used <= set(phrases.codes("reason"))
    refusals = set(re.findall(r'StepRefused\(\s*"(\w+)"', text))
    assert refusals and refusals <= set(phrases.codes("step"))
    assert {c.number for r in START for c in rules.checks(numbers(r), r)} <= set(
        phrases.codes("number")
    )
    assert {c.number for _, _, c in INFERRED_LIMITS} <= set(phrases.codes("number"))
    assert set(phrases.codes("inferred")) == {*rules.INFERRED_BY}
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


# -- a surface that was filled from a reference shape -------------------------------


def filled(**changed):
    """Between the slices it goes further than the limits; at them and past the ends it keeps to them."""
    base = numbers("surface", outline_max_px=0.0, ends_added_px=0.0, ends_removed_px=0.0, ends_alone_px=0.0)
    return base | {"added_max_px": 3.0, "removed_max_px": 3.0, "change_alone_px": 3.0, "added_new_px": 3.0} | changed


def test_the_hidden_slices_stand_in_for_the_limits_between_the_slices():
    v = judge("surface", filled(), Tier.A, hidden_slices_decide=True)
    assert (v.decision, v.reasons, v.tier) == ("modelled", ["filled_from_reference", "local_change"], Tier.C)
    assert v.modelled_by_ai and v.state is State.CARE
    v = judge("surface", filled())
    assert (v.decision, v.reasons) == ("rejected", ["added", "removed", "local_change"])


@pytest.mark.parametrize(("number", "limit"), [(n, x) for r, n, _, _, x in LIMITS if r == "surface"])
def test_what_is_not_rejected_without_them_stays_as_it_is(number, limit):
    """So nothing becomes easier to call measured, and nothing that was shown is refused."""
    n = numbers("surface", outline_max_px=9.0, ends_added_px=9.0, ends_removed_px=9.0, ends_alone_px=9.0)
    for share in (0.999, 1.001):
        without = judge("surface", n | {number: share * limit})
        if without.decision != "rejected":
            assert judge("surface", n | {number: share * limit}, hidden_slices_decide=True) == without


@pytest.mark.parametrize(
    ("number", "reason", "limit"),
    [
        ("outline_max_px", "outline", 1.5), ("ends_added_px", "added", 1.5), ("ends_removed_px", "removed", 1.5),
        ("ends_alone_px", "local_change", 2.0), ("voxel_depth_max_px", "removed", 2.0),
        ("change_max_mm", "far_from_measured_model", 2.0), ("volume_change_pct", "volume", 25.0),
        ("shift_in_slice_px", "shifted", 0.5), ("shift_across_mm", "shifted", 1.0),
    ],
)  # fmt: skip
def test_the_slices_the_ends_and_the_ceiling_still_refuse(number, reason, limit):
    def of(share):
        return judge("surface", filled(**{number: share * limit}), hidden_slices_decide=True)

    assert of(0.999).decision == "modelled"
    assert (of(1.001).decision, of(1.001).reasons) == ("rejected", [reason])


def test_every_number_of_the_second_table_has_a_sentence():
    table = rules.checks(filled(**{rules.FILLED: True}), "surface")
    assert {c.number for c in table} <= set(phrases.codes("number"))
    assert {c.reason for c in table} | {"filled_from_reference"} <= set(phrases.codes("reason"))


def test_who_may_ask_the_hidden_slices():
    better, worse = HeldOut(error_mm=0.1, pipeline_error_mm=0.2), HeldOut(error_mm=0.3, pipeline_error_mm=0.2)
    ask = rules.hidden_slices_decide
    assert ask("surface", ["fit_reference", "fair"], better)
    assert not ask("surface", ["fit_reference"], worse) and not ask("surface", ["fit_reference"], None)
    assert not ask("surface", ["fit_reference", "script"], better)
    assert not ask("surface", ["rebuild"], better) and not ask("estimate", ["fit_reference"], better)


# -- against the measured surface --------------------------------------------------------------


def test_only_what_departs_further_than_the_measured_surface_is_held_against_a_part():
    already = numbers("surface", added_max_px=9.0, removed_max_px=9.0, added_changed_px=0.0, removed_changed_px=0.0)
    assert judge("surface", already).decision == "measured"
    for side in ("added", "removed"):
        for value, decision in ((1.499, "measured"), (1.501, "rejected")):
            assert judge("surface", already | {f"{side}_changed_px": value}).decision == decision
    # Where nothing was compared with the measured surface the whole number counts.
    assert judge("surface", numbers("surface", added_max_px=1.6)).reasons == ["added"]
