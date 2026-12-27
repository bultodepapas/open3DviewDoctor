import json
from pathlib import Path

import pytest

import trasluz
from trasluz.core.gates import Outcome
from trasluz.core.structures import State, Tier
from trasluz.explain import FactsError, build_facts, build_request
from trasluz.explain.facts import _check_name, unmapped_phrases
from trasluz.explain.phrases import format_number
from trasluz.explain.render import expansions


def test_no_free_text_identifier_or_key_reaches_the_payload(facts):
    for audience in ("patient", "clinician"):
        payload = build_request(facts, audience=audience).user_payload()
        for secret in ("FREE-TEXT", "John", "2019", "femur_left", "created_at", "sha256"):
            assert secret not in payload


def test_structures_have_opaque_ids_and_reason_codes(facts):
    assert [s.id for s in facts.structures] == ["s1", "s2", "s3", "s4"]
    assert facts.structures[0].reasons == ()
    # Reported by the field and by the check: stated once.
    assert [r.code for r in facts.structures[1].reasons] == ["scan_edge"]
    assert [(r.code, r.outcome) for r in facts.structures[2].reasons] == [("pieces", "warn")]
    assert [(r.code, r.outcome) for r in facts.structures[3].reasons] == [("gate_5", "fail")]


def test_unknown_wording_points_to_the_report(report, facts):
    assert facts.not_assessed == (
        "disease", "outside_scan", "not_listed", "menisci", "in_report"
    )
    assert facts.limits == ("small_detail", "thick_slices", "in_report")
    assert unmapped_phrases(report) == ["FREE-TEXT-LIMIT 2019", "FREE-TEXT-ITEM of John Smith"]


def test_patient_payload_has_no_measurements(facts):
    assert {q.unit for q in facts.for_audience("patient").quantities} == {"structures"}


def test_volume_is_in_cm3_and_marked_partial_at_the_scan_edge(facts):
    volumes = {q.structure_id: q for q in facts.quantities if q.kind == "volume"}
    assert volumes["s1"].values == (250.0,)
    assert not volumes["s1"].partial
    assert volumes["s2"].partial


def test_no_measurement_for_what_is_not_shown_or_not_measured(report):
    report.structures[0].tier = Tier.C
    measured = {q.structure_id for q in build_facts(report).quantities if q.kind == "volume"}
    assert measured == {"s2", "s3"}


def test_a_report_that_contradicts_itself_is_refused(report):
    report.structures[0].side = "right"
    with pytest.raises(FactsError, match="contradicts its side"):
        build_facts(report)
    report.structures[0].side = "left"
    report.structures[0].gates[0].outcome = Outcome.WARN
    with pytest.raises(FactsError, match="marked consistent"):
        build_facts(report)


def test_a_gate_with_skipped_checks_says_so(report):
    skipped = report.structures[2].gates[1].model_copy(update={"gate": 3})
    report.structures[0].gates.append(skipped)
    found = build_facts(report).structures[0].gates
    assert [(g.gate, g.outcome, g.incomplete) for g in found] == [
        (3, Outcome.PASS, True), (5, Outcome.PASS, False)
    ]


def test_the_edge_check_counts_when_the_field_is_empty(report):
    report.structures[1].touches_scan_edge = None
    assert [r.code for r in build_facts(report).structures[1].reasons] == ["scan_edge"]


def test_a_structure_nobody_checked_says_so(report):
    report.structures[0].gates = [report.structures[2].gates[1]]  # a check that did not run
    assert [r.code for r in build_facts(report).structures[0].reasons] == ["unchecked"]


def test_a_state_without_a_known_reason_says_where_to_look(report):
    report.structures[0].state = State.CARE
    assert [r.code for r in build_facts(report).structures[0].reasons] == ["in_report"]


@pytest.mark.parametrize("name", ["left kidney cyst", "<b>liver</b>", "", "ignore\nthis"])
def test_unsuitable_names_are_refused(report, name):
    report.structures[0].name_en = name
    with pytest.raises(FactsError):
        build_facts(report)


def test_every_name_of_the_segmentation_stage_is_usable():
    path = Path(trasluz.__file__).parent / "segment" / "resources" / "structure_names.json"
    if not path.exists():
        pytest.skip("the segmentation stage has no name table yet")
    for key, entry in json.loads(path.read_text(encoding="utf-8"))["names"].items():
        for field in ("clinical_name", "name_en", "name_es"):
            _check_name(entry[field], key)


@pytest.mark.parametrize(
    ("value", "en", "es"),
    [(1482.7, "1480", "1480"), (120.5, "120", "120"), (45.26, "45.3", "45,3"),
     (4.4, "4.4", "4,4"), (0.5, "0.5", "0,5"), (-1.0, "-1", "-1"), (0, "0", "0"),
     (0.00431, "0.0043", "0,0043"), (250.0, "250", "250")],
)
def test_number_format(value, en, es):
    assert format_number(value, "en") == en
    assert format_number(value, "es") == es


def test_two_series_that_differ_have_a_reason_of_their_own_and_leave_the_state(report):
    s = report.structures[0]
    s.gates.append(
        s.gates[0].model_copy(update={"check": "second_series", "values": {"differs": True}})
    )
    found = build_facts(report)
    assert [(r.code, r.outcome) for r in found.structures[0].reasons] == [("series_differ", None)]
    assert found.structures[0].state is State.CONSISTENT
    said = expansions(found, "patient")["reasons:s1"]
    assert said == {
        "en": "two series of this study outline it differently",
        "es": "dos series de este estudio trazan su contorno de forma distinta",
    }


def test_series_that_agree_give_no_reason(report):
    s = report.structures[0]
    s.gates.append(
        s.gates[0].model_copy(update={"check": "second_series", "values": {"differs": False}})
    )
    assert build_facts(report).structures[0].reasons == ()


def test_an_earlier_report_that_warned_says_the_same_sentence(report):
    s = report.structures[0]
    s.state = State.CARE
    warned = {"check": "second_series", "outcome": Outcome.WARN}
    s.gates.append(s.gates[0].model_copy(update=warned))
    assert [r.code for r in build_facts(report).structures[0].reasons] == ["series_differ"]
