"""Which skills are chosen from which facts. Every study here is invented."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from trasluz.core.report import Acquisition, FidelityReport, StructureReport
from trasluz.core.structures import State, Tier
from trasluz.ingest import SeriesRecord, StackRecord, StudyRecord
from trasluz.segment.table import _resource
from trasluz.skills import (
    ALWAYS,
    CORE,
    PARTS,
    REGIONS,
    SkillFacts,
    facts_from_records,
    identify,
    list_skills,
    load_skill,
    select_skills,
)
from trasluz.skills import select as rules
from trasluz.triage import triage


def chosen(facts):
    """What the rules choose for the kind of image, for the pair of kind and part, for the reader
    and for the work: every layer but the ones that only follow from the kind or the part."""
    found = identify(facts).skills
    kind = [n for n in found["kind"] if n not in ("kind-ct", "kind-mr")]
    return [CORE, *kind, *found["kind_and_part"], *found["reader"], *found["work"]]


def whole(*keys):
    return dict.fromkeys(keys, True)


def cut(*keys):
    return dict.fromkeys(keys, False)


CHEST = whole("heart", "lung_upper_lobe_left", "lung_upper_lobe_right", "trachea") | cut(
    "liver", "spleen", "kidney_left", "vertebrae_T1", "humerus_left"
)
ABDOMEN = whole("liver", "kidney_left", "kidney_right", "vertebrae_L1", "vertebrae_L2") | cut(
    "heart", "lung_lower_lobe_left", "femur_left"
)
#: (modality, structures found, the skills for the images)
FOUND = {
    "chest": ("CT", CHEST, ["ct-chest"]),
    "chest, heart cut": (
        "CT",
        whole("lung_upper_lobe_left", "lung_upper_lobe_right") | cut("heart"),
        ["ct-chest"],
    ),
    "abdomen": ("CT", ABDOMEN, ["ct-abdomen-pelvis"]),
    "pelvis": (
        "CT",
        whole("urinary_bladder", "hip_left", "hip_right") | cut("femur_left"),
        ["ct-abdomen-pelvis"],
    ),
    "trunk": ("CT", ABDOMEN | CHEST | whole("kidney_left"), ["ct-trunk-whole-body"]),
    "whole body": (
        "CT",
        ABDOMEN | CHEST | whole("kidney_left", "skull", "brain"),
        ["ct-trunk-whole-body", "ct-head-neck"],
    ),
    "head": ("CT", whole("brain") | cut("skull", "vertebrae_C1"), ["ct-head-neck"]),
    "neck": (
        "CT",
        whole("thyroid_gland") | cut("trachea", "lung_upper_lobe_left"),
        ["ct-head-neck"],
    ),
    "lower back": (
        "CT",
        whole("vertebrae_L2", "vertebrae_L3") | cut("kidney_left", "hip_left"),
        ["ct-spine"],
    ),
    "neck spine": (
        "CT",
        whole("vertebrae_C3", "vertebrae_C4") | cut("skull"),
        ["ct-head-neck", "ct-spine"],
    ),
    "shoulder": ("CT", cut("humerus_left", "scapula_left", "rib_left_2"), ["ct-bone-extremity"]),
    "shoulder blade": ("CT", whole("scapula_left"), ["ct-bone-extremity"]),
    "hand": ("CT", {}, ["read-series"]),
    "a vessel only": ("CT", cut("aorta"), ["read-series"]),
    "MR lower back": (
        "MR",
        whole("intervertebral_discs") | cut("vertebrae", "spinal_cord", "kidney_left"),
        ["mr-spine"],
    ),
    "MR neck": ("MR", cut("vertebrae", "spinal_cord", "brain"), ["mr-spine"]),
    "MR abdomen": (
        "MR",
        whole("liver", "spleen") | cut("vertebrae", "aorta"),
        ["mr-abdomen-pelvis"],
    ),
    "MR pelvis": (
        "MR",
        whole("urinary_bladder") | cut("femur_left", "vertebrae"),
        ["mr-abdomen-pelvis"],
    ),
    "MR head": ("MR", whole("brain") | cut("vertebrae", "spinal_cord"), ["mr-brain"]),
    "MR head, cut": ("MR", cut("brain"), ["mr-brain"]),
    "MR knee": ("MR", cut("femur_right"), ["mr-joint"]),
    "MR shoulder": ("MR", cut("scapula_right", "clavicula_right"), ["mr-joint"]),
    "MR wrist": ("MR", {}, ["read-series"]),
    "MR chest": ("MR", whole("heart") | cut("lung_left"), ["mr-chest"]),
}


@pytest.mark.parametrize("case", FOUND)
def test_the_region_is_read_off_the_structures(case):
    modality, structures, expected = FOUND[case]
    facts = SkillFacts(modality=modality, structures=structures)
    assert chosen(facts) == [CORE, *expected]


def test_before_a_build_the_series_are_read_and_no_region_is_guessed():
    for modality in ("CT", "MR", "unknown"):
        assert chosen(SkillFacts(modality=modality)) == [CORE, "read-series"]


@pytest.mark.parametrize(
    ("modality", "region", "skill"),
    [(m, r, name) for (m, r), name in rules._STATED.items()],
)
def test_a_region_stated_by_a_person_counts_before_a_build(modality, region, skill):
    facts = SkillFacts(modality=modality, region=region)
    assert chosen(facts) == [CORE, "read-series", skill]


def test_a_region_without_a_skill_for_this_kind_of_scan_changes_nothing():
    assert chosen(SkillFacts(modality="MR", region="head_neck")) == [CORE, "read-series"]
    assert {r for _, r in rules._STATED} == set(REGIONS)


def test_a_stated_region_is_kept_next_to_what_was_found():
    facts = SkillFacts(modality="CT", region="limb", structures=whole("urinary_bladder"))
    assert chosen(facts) == [CORE, "ct-bone-extremity", "ct-abdomen-pelvis"]
    facts = SkillFacts(modality="CT", region="limb", structures={})
    assert chosen(facts) == [CORE, "ct-bone-extremity"]


def test_a_coded_spine_wins_over_whole_organs():
    facts = SkillFacts(modality="MR", coded_spine=True, structures=whole("urinary_bladder"))
    assert chosen(facts) == [CORE, "mr-spine"]
    assert chosen(SkillFacts(modality="CT", coded_spine=True)) == [
        CORE,
        "read-series",
        "ct-spine",
    ]


@pytest.mark.parametrize("kind", ["CR", "DX"])
def test_an_xray_gets_the_2d_skill_and_no_other(kind):
    assert chosen(SkillFacts(other_kinds={kind})) == [CORE, "kind-xray"]


@pytest.mark.parametrize("kind", ["US", "MG", "PT", "NM", "XA", "RF", "SC", "OT", "OTHER"])
def test_other_kinds_are_unsupported(kind):
    assert chosen(SkillFacts(other_kinds={kind})) == [CORE, "kind-other"]


def test_an_empty_study_is_unsupported():
    assert chosen(SkillFacts()) == [CORE, "kind-other"]


def test_mixed_studies():
    pet_ct = SkillFacts(modality="CT", other_kinds={"PT", "SC"}, structures=CHEST)
    assert chosen(pet_ct) == [CORE, "kind-other", "ct-chest"]
    screenshots = SkillFacts(modality="CT", other_kinds={"SC", "OT"}, structures=CHEST)
    assert chosen(screenshots) == [CORE, "ct-chest"]
    xray_and_ultrasound = SkillFacts(other_kinds={"DX", "US"})
    assert chosen(xray_and_ultrasound) == [CORE, "kind-xray", "kind-other"]


def test_audience_and_studio_come_last():
    facts = SkillFacts(modality="CT", structures=CHEST, audience="patient", studio=True)
    assert chosen(facts) == [CORE, "ct-chest", "explain-patient", "studio-blender"]
    facts = SkillFacts(modality="CT", structures=CHEST, audience="clinician")
    assert chosen(facts) == [CORE, "ct-chest", "explain-clinician"]


def test_every_skill_can_be_chosen_and_every_choice_exists():
    cases = [SkillFacts(modality=m, structures=s) for m, s, _ in FOUND.values()]
    cases += [SkillFacts(modality=m, region=r) for m, r in rules._STATED]
    cases += [SkillFacts(other_kinds={k}) for k in ("DX", "US")]
    cases += [SkillFacts(audience=a, studio=True) for a in ("patient", "clinician")]
    cases += [SkillFacts(modelling=m) for m in ("modeller", "auditor")]
    cases += [SkillFacts(modality="MR", coded_parts={p}, modelling="modeller") for p in PARTS]
    chosen = set().union(*map(select_skills, cases))
    assert chosen == {s.name for s in list_skills()}


# -- the layers ----------------------------------------------------------------


def test_every_study_starts_with_the_same_two_skills():
    for facts in (SkillFacts(), SkillFacts(modality="CT"), SkillFacts(other_kinds={"DX"})):
        assert select_skills(facts)[:2] == list(ALWAYS) == [CORE, "identify-study"]


def test_an_mr_of_the_spine_for_a_modeller_layer_by_layer():
    found = identify(SkillFacts(modality="MR", coded_spine=True, modelling="modeller"))
    assert found.kinds == ["MR"] and found.parts == {"spine": "scanner_code"}
    assert found.skills == {
        "always": [CORE, "identify-study"],
        "kind": ["kind-mr", "read-series"],
        "part": ["part-spine"],
        "kind_and_part": ["mr-spine"],
        "reader": [],
        "work": ["blender-modeller", "model-eyes"],
        "work_and_part": ["model-spine"],
    }
    assert found.names() == [n for layer in rules.LAYERS for n in found.skills[layer]]
    # Without the work of modelling, how to model the part is not sent.
    assert "model-spine" not in select_skills(SkillFacts(modality="MR", coded_spine=True))


def test_a_radiograph_of_an_arm_gets_the_skill_for_radiographs_and_the_one_for_arms():
    facts = SkillFacts(other_kinds={"DX"}, coded_parts={"upper_limb"})
    assert select_skills(facts) == [CORE, "identify-study", "kind-xray", "part-upper-limb"]
    assert identify(facts).kinds == ["xray"]


def test_the_part_comes_from_the_strongest_source_that_names_it():
    after_build = SkillFacts(
        modality="MR",
        structures=cut("vertebrae", "spinal_cord"),
        coded_parts={"spine"},
        region="spine",
    )
    assert identify(after_build).parts == {"spine": "labelled_structures"}
    stated = SkillFacts(modality="CT", region="trunk")
    assert identify(stated).parts == {"chest": "person", "abdomen_pelvis": "person"}
    shoulder = SkillFacts(modality="MR", structures=cut("scapula_right", "clavicula_right"))
    assert identify(shoulder).parts == {"upper_limb": "labelled_structures"}
    knee = SkillFacts(modality="MR", structures=cut("femur_right"))
    assert identify(knee).parts == {"lower_limb": "labelled_structures"}


def test_a_part_that_only_a_person_named_is_not_said_to_be_labelled():
    facts = SkillFacts(modality="CT", region="chest", structures=ABDOMEN)
    assert chosen(facts) == [CORE, "ct-chest", "ct-abdomen-pelvis"]
    assert identify(facts).parts == {"abdomen_pelvis": "labelled_structures", "chest": "person"}
    # A spine by the scanner's code: the software labelled one here, and none there.
    for structures, source in (
        (cut("vertebrae", "kidney_left"), "labelled_structures"),
        (whole("kidney_left"), "scanner_code"),
    ):
        found = identify(SkillFacts(modality="MR", coded_spine=True, structures=structures))
        assert found.parts == {"spine": source}


def test_a_head_with_a_whole_brain_is_both_parts():
    head = SkillFacts(modality="CT", structures=whole("brain") | cut("skull"))
    assert set(identify(head).parts) == {"head_neck", "brain"}
    neck = SkillFacts(modality="CT", structures=whole("thyroid_gland") | cut("skull", "brain"))
    assert set(identify(neck).parts) == {"head_neck"}


def test_a_file_that_does_not_say_what_it_is_leaves_both_questions_open():
    found = identify(SkillFacts(modality="unknown"))
    assert found.kinds == ["unclear"] and found.part_unknown
    assert found.skills["kind"] == ["read-series"]


def test_every_part_has_its_skill_and_a_way_to_model_it():
    have = {s.name for s in list_skills()}
    for part in PARTS:
        assert f"part-{part.replace('_', '-')}" in have
        found = identify(SkillFacts(modality="CT", coded_parts={part}, modelling="modeller"))
        assert len(found.skills["work_and_part"]) == 1, part
    arm_and_leg = SkillFacts(modality="CT", coded_parts={"upper_limb", "lower_limb"})
    arm_and_leg = arm_and_leg.model_copy(update={"modelling": "modeller"})
    assert identify(arm_and_leg).skills["work_and_part"] == ["model-limb"]


def test_a_coded_part_names_the_pair_before_a_build():
    facts = SkillFacts(modality="CT", coded_parts={"chest"})
    assert chosen(facts) == [CORE, "read-series", "ct-chest"]
    # After a build the structures decide, and the code only adds its part.
    facts = SkillFacts(modality="CT", coded_parts={"chest"}, structures=ABDOMEN)
    assert chosen(facts) == [CORE, "ct-abdomen-pelvis"]
    assert identify(facts).parts == {
        "abdomen_pelvis": "labelled_structures",
        "chest": "scanner_code",
    }


def test_what_the_agent_sees_counts_only_where_nothing_else_names_a_part():
    unknown = SkillFacts(other_kinds={"CR"})
    assert identify(unknown).part_unknown and identify(unknown).parts == {}
    seen = SkillFacts(other_kinds={"CR"}, seen_part="upper_limb")
    assert identify(seen).parts == {"upper_limb": "agent"} and not identify(seen).part_unknown
    assert "part-upper-limb" in select_skills(seen)
    coded = SkillFacts(modality="MR", coded_spine=True, seen_part="brain")
    assert identify(coded).parts == {"spine": "scanner_code"}
    # Nothing that has parts: an ultrasound alone leaves no question open.
    assert not identify(SkillFacts(other_kinds={"US"})).part_unknown


def test_what_a_study_adds_fits_into_one_answer_of_the_chat():
    """The chat passes on 60,000 bytes of one result, and 200,000 where the agent may model."""
    cases = [SkillFacts(modality=m, structures=s) for m, s, _ in FOUND.values()]
    cases += [SkillFacts(modality=m, region=r) for m, r in rules._STATED]
    cases += [SkillFacts(modality="CT", coded_parts={"brain", "head_neck"}, other_kinds={"DX"})]
    for modelling, limit in ((None, 60_000), ("modeller", 200_000)):
        for facts in cases:
            names = select_skills(facts.model_copy(update={"modelling": modelling}))
            sent = [load_skill(n) for n in names if n not in ALWAYS]
            assert len(json.dumps(sent).encode()) < 0.9 * limit, names


def test_the_rules_use_real_structure_keys():
    used = rules._KIDNEYS_BLADDER | rules._UPPER_LOBES | rules._LONG_BONES | rules._GIRDLES
    assert used | rules._MR_SPINE <= set(_resource()["names"])


def test_free_text_is_not_a_fact():
    for bad in ({"region": "left knee"}, {"modality": "PT"}, {"note": "x"}, {"other_kinds": {"x"}}):
        with pytest.raises(ValidationError):
            SkillFacts(**bad)


# -- from the records of the pipeline ---------------------------------------


def series(modality, number=1, *, source="dicom", spine=None, usable=True, body_part=None):
    stack = StackRecord(
        stack_id=f"s{number:02d}-1",
        usable=usable,
        n_slices=40,
        shape=(64, 64, 40),
        voxel_size_mm=(1.0, 1.0, 1.0),
        largest_voxel_side_mm=1.0,
        slice_axis=2,
        affine_lps=[[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]],
        orientation="axial",
    )
    return SeriesRecord(
        series_id=f"s{number:02d}",
        source=source,
        modality=modality,
        n_files=40,
        n_frames=40,
        encoding="nifti" if source == "nifti" else "classic",
        sha256="0" * 64,
        spine=spine,
        body_part=body_part,
        stacks=[stack],
    )


def records(*items):
    study = StudyRecord(pipeline_version="test", readers={}, n_files_seen=1, series=list(items))
    return study, triage(study)


def report(modality, structures):
    return FidelityReport(
        pipeline_version="test",
        source=[],
        acquisition=Acquisition(
            modality=modality,
            shape=(64, 64, 40),
            voxel_size_mm=(1, 1, 1),
            largest_voxel_side_mm=1,
        ),
        best_possible_tier=Tier.A,
        structures=[
            StructureReport(
                key=key,
                label=n,
                clinical_name="x",
                name_en="x",
                name_es="x",
                tier=Tier.A,
                state=state,
                touches_scan_edge=edge,
            )
            for n, (key, state, edge) in enumerate(structures, 1)
        ],
    )


def test_facts_of_a_ct_with_a_report():
    built = report(
        "CT",
        [
            ("heart", State.CONSISTENT, False),
            ("liver", State.CARE, True),
            ("kidney_left", State.NOT_RELIABLE, False),
            ("aorta", State.CONSISTENT, None),
        ],
    )
    facts = facts_from_records(*records(series("CT")), built, audience="patient")
    # A structure that is not reliable says nothing about the region, and "unknown" is not whole.
    assert facts.structures == {"heart": True, "liver": False, "aorta": False}
    assert chosen(facts) == [CORE, "ct-chest", "explain-patient"]


def test_facts_follow_the_chosen_stack():
    pet_ct = facts_from_records(*records(series("PT", 1), series("CT", 2)))
    assert (pet_ct.modality, pet_ct.other_kinds) == ("CT", {"PT"})
    both = records(series("CT", 1), series("MR", 2, spine=True))
    by_hand = facts_from_records(*both, stack_id="s02-1")
    assert (by_hand.modality, by_hand.coded_spine) == ("MR", True)


def test_facts_when_nothing_can_be_built():
    xray = facts_from_records(*records(series("DX")))
    assert chosen(xray) == [CORE, "kind-xray"]
    broken_ct = facts_from_records(*records(series("CT", usable=False)))
    assert chosen(broken_ct) == [CORE, "read-series"]


def test_a_nifti_file_does_not_say_what_it_is_until_a_task_is_given():
    study = records(series("OTHER", source="nifti"))
    assert facts_from_records(*study).modality == "unknown"
    assert chosen(facts_from_records(*study)) == [CORE, "read-series"]
    assert facts_from_records(*study, task="total").modality == "CT"
    assert facts_from_records(*study, task="total_mr").modality == "MR"


def test_the_coded_body_part_of_the_series_that_is_used():
    xray = facts_from_records(*records(series("DX", body_part="elbow")))
    assert xray.coded_parts == {"upper_limb"}
    assert select_skills(xray) == [CORE, "identify-study", "kind-xray", "part-upper-limb"]
    both = records(series("CT", 1, body_part="chest"), series("MR", 2, body_part="spine_low"))
    assert facts_from_records(*both, stack_id="s02-1").coded_parts == {"spine"}
    assert facts_from_records(*both, stack_id="s01-1").coded_parts == {"chest"}
    # A code without instructions of its own, and no code at all.
    assert facts_from_records(*records(series("CT", body_part="breast"))).coded_parts == set()
    assert facts_from_records(*records(series("CT"))).coded_parts == set()
    assert (
        facts_from_records(*records(series("CR")), seen_part="lower_limb").seen_part == "lower_limb"
    )


def test_every_code_of_the_body_part_table_is_known_here():
    from trasluz.ingest import about
    from trasluz.skills.facts import PART_OF_CODE, PART_OF_REGION

    assert set(PART_OF_CODE) <= set(about.PARTS)
    assert set(about.PARTS) - set(PART_OF_CODE) == {"breast", "whole_body"}
    assert {p for parts in PART_OF_CODE.values() for p in parts} == set(PARTS)
    assert set(PART_OF_REGION) == set(REGIONS)
