"""Which skills are chosen from which facts. Every study here is invented."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from trasluz.core.report import Acquisition, FidelityReport, StructureReport
from trasluz.core.structures import State, Tier
from trasluz.ingest import SeriesRecord, StackRecord, StudyRecord
from trasluz.segment.table import _resource
from trasluz.skills import CORE, REGIONS, SkillFacts, facts_from_records, list_skills, select_skills
from trasluz.skills import select as rules
from trasluz.triage import triage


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
    "MR chest": ("MR", whole("heart") | cut("lung_left"), ["read-series"]),
}


@pytest.mark.parametrize("case", FOUND)
def test_the_region_is_read_off_the_structures(case):
    modality, structures, expected = FOUND[case]
    facts = SkillFacts(modality=modality, structures=structures)
    assert select_skills(facts) == [CORE, *expected]


def test_before_a_build_the_series_are_read_and_no_region_is_guessed():
    for modality in ("CT", "MR", "unknown"):
        assert select_skills(SkillFacts(modality=modality)) == [CORE, "read-series"]


@pytest.mark.parametrize(
    ("modality", "region", "skill"),
    [(m, r, name) for (m, r), name in rules._STATED.items()],
)
def test_a_region_stated_by_a_person_counts_before_a_build(modality, region, skill):
    facts = SkillFacts(modality=modality, region=region)
    assert select_skills(facts) == [CORE, "read-series", skill]


def test_a_region_without_a_skill_for_this_kind_of_scan_changes_nothing():
    assert select_skills(SkillFacts(modality="MR", region="chest")) == [CORE, "read-series"]
    assert {r for _, r in rules._STATED} == set(REGIONS)


def test_a_stated_region_is_kept_next_to_what_was_found():
    facts = SkillFacts(modality="CT", region="limb", structures=whole("urinary_bladder"))
    assert select_skills(facts) == [CORE, "ct-bone-extremity", "ct-abdomen-pelvis"]
    facts = SkillFacts(modality="CT", region="limb", structures={})
    assert select_skills(facts) == [CORE, "ct-bone-extremity"]


def test_a_coded_spine_wins_over_whole_organs():
    facts = SkillFacts(modality="MR", coded_spine=True, structures=whole("urinary_bladder"))
    assert select_skills(facts) == [CORE, "mr-spine"]
    assert select_skills(SkillFacts(modality="CT", coded_spine=True)) == [
        CORE,
        "read-series",
        "ct-spine",
    ]


@pytest.mark.parametrize("kind", ["CR", "DX"])
def test_an_xray_gets_the_2d_skill_and_no_other(kind):
    assert select_skills(SkillFacts(other_kinds={kind})) == [CORE, "xray-2d"]


@pytest.mark.parametrize("kind", ["US", "MG", "PT", "NM", "XA", "RF", "SC", "OT", "OTHER"])
def test_other_kinds_are_unsupported(kind):
    assert select_skills(SkillFacts(other_kinds={kind})) == [CORE, "unsupported-modalities"]


def test_an_empty_study_is_unsupported():
    assert select_skills(SkillFacts()) == [CORE, "unsupported-modalities"]


def test_mixed_studies():
    pet_ct = SkillFacts(modality="CT", other_kinds={"PT", "SC"}, structures=CHEST)
    assert select_skills(pet_ct) == [CORE, "ct-chest", "unsupported-modalities"]
    screenshots = SkillFacts(modality="CT", other_kinds={"SC", "OT"}, structures=CHEST)
    assert select_skills(screenshots) == [CORE, "ct-chest"]
    xray_and_ultrasound = SkillFacts(other_kinds={"DX", "US"})
    assert select_skills(xray_and_ultrasound) == [CORE, "xray-2d", "unsupported-modalities"]


def test_audience_and_studio_come_last():
    facts = SkillFacts(modality="CT", structures=CHEST, audience="patient", studio=True)
    assert select_skills(facts) == [CORE, "ct-chest", "explain-patient", "studio-blender"]
    facts = SkillFacts(modality="CT", structures=CHEST, audience="clinician")
    assert select_skills(facts) == [CORE, "ct-chest", "explain-clinician"]


def test_every_skill_can_be_chosen_and_every_choice_exists():
    cases = [SkillFacts(modality=m, structures=s) for m, s, _ in FOUND.values()]
    cases += [SkillFacts(modality=m, region=r) for m, r in rules._STATED]
    cases += [SkillFacts(other_kinds={k}) for k in ("DX", "US")]
    cases += [SkillFacts(audience=a, studio=True) for a in ("patient", "clinician")]
    cases += [SkillFacts(modelling=m) for m in ("modeller", "auditor")]
    chosen = set().union(*map(select_skills, cases))
    assert chosen == {s.name for s in list_skills()}


def test_the_rules_use_real_structure_keys():
    used = rules._KIDNEYS_BLADDER | rules._UPPER_LOBES | rules._LONG_BONES | rules._GIRDLES
    assert used | rules._MR_SPINE <= set(_resource()["names"])


def test_free_text_is_not_a_fact():
    for bad in ({"region": "left knee"}, {"modality": "PT"}, {"note": "x"}, {"other_kinds": {"x"}}):
        with pytest.raises(ValidationError):
            SkillFacts(**bad)


# -- from the records of the pipeline ---------------------------------------


def series(modality, number=1, *, source="dicom", spine=None, usable=True):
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
    assert select_skills(facts) == [CORE, "ct-chest", "explain-patient"]


def test_facts_follow_the_chosen_stack():
    pet_ct = facts_from_records(*records(series("PT", 1), series("CT", 2)))
    assert (pet_ct.modality, pet_ct.other_kinds) == ("CT", {"PT"})
    both = records(series("CT", 1), series("MR", 2, spine=True))
    by_hand = facts_from_records(*both, stack_id="s02-1")
    assert (by_hand.modality, by_hand.coded_spine) == ("MR", True)


def test_facts_when_nothing_can_be_built():
    xray = facts_from_records(*records(series("DX")))
    assert select_skills(xray) == [CORE, "xray-2d"]
    broken_ct = facts_from_records(*records(series("CT", usable=False)))
    assert select_skills(broken_ct) == [CORE, "read-series"]


def test_a_nifti_file_does_not_say_what_it_is_until_a_task_is_given():
    study = records(series("OTHER", source="nifti"))
    assert facts_from_records(*study).modality == "unknown"
    assert select_skills(facts_from_records(*study)) == [CORE, "read-series"]
    assert facts_from_records(*study, task="total").modality == "CT"
    assert facts_from_records(*study, task="total_mr").modality == "MR"
