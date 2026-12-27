import copy
import json
import re
from pathlib import Path

import pytest

from trasluz.explain import ExplainResponse, TemplateProvider, build_facts, build_request, check
from trasluz.explain.phrases import anatomy_groups, find_terms, load, words
from trasluz.explain.render import fill

CASES = json.loads(
    (Path(__file__).parent / "fixtures" / "bad_cases.json").read_text(encoding="utf-8")
)["cases"]


def _segment(answer, name):
    for s in answer["segments"]:
        if name in (s["structure_id"], s["section"]):
            return s
    raise KeyError(name)


def _apply(case, answer):
    answer = copy.deepcopy(answer)
    segment = _segment(answer, case["segment"])
    if case.get("drop"):
        answer["segments"].remove(segment)
    if "copy_as" in case:
        answer["segments"].append({**copy.deepcopy(segment), "structure_id": case["copy_as"]})
    for language, text in case.get("replace", {}).items():
        segment["text"][language] = text
    for language, text in case.get("add", {}).items():
        segment["text"][language] += text
    return answer


def _verdict(answer, request):
    return check(ExplainResponse.model_validate(answer | {"request_id": request.request_id}), request)


def test_the_good_answer_is_accepted(good, request_patient):
    verdict = _verdict(good, request_patient)
    assert verdict.accepted, verdict.violations


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_each_bad_answer_is_rejected_for_its_reason(case, good, request_patient):
    verdict = _verdict(_apply(case, good), request_patient)
    assert not verdict.accepted
    assert verdict.rules == set(case["rules"]), verdict.violations


# Harmful sentences that a list of forbidden words alone would let through.
@pytest.mark.parametrize(
    ("language", "sentence"),
    [("en", s) for s in (
        "Its volume went up.", "The popliteus is here.", "It looks a little rough.",
        "Get this looked at soon.", "No action is required.", "The bone is thinning.",
        "There is a gap in it.", "It has a hole.", "All clear.", "It hurts.",
        "This part is different.", "The other shape is here.", "Everything checks out.",
        "It is not visible.", "Le foie est malade dans cette image.",
        "It may be the reason you came for this scan.", "What you have may come from here.",
        "There is an area in it that has been noted.", "A part of it was taken.",
        "Part of it had to go.", "Take this report with you and go for the scans.",
        "The scan shows it the way it is made to be.",
    )] + [("es", s) for s in (
        "Hay algo raro en esta forma.", "Está torcido.", "Se ve un hueco en esta forma.",
        "Hay pérdida de hueso.", "Le falta calcio.", "No requiere nada.",
        "Puede ser el motivo de su estudio.", "Hay una zona en ella que puede ser lo que usted tiene.",
        "La zona está tomada.", "Una parte fue tomada.",
    )],
)
def test_harmful_sentences_are_rejected(good, request_patient, language, sentence):
    _segment(good, "s1")["text"][language] += " " + sentence
    assert not _verdict(good, request_patient).accepted


@pytest.mark.parametrize(
    ("language", "sentence"),
    [("en", "This shape comes from the images of your scan."),
     ("en", "The computer followed its outline in the images."),
     ("es", "Esta forma viene de las imágenes de su estudio."),
     ("es", "El programa siguió su contorno en las imágenes.")],
)
def test_plain_connecting_sentences_are_accepted(good, request_patient, language, sentence):
    _segment(good, "s1")["text"][language] += " " + sentence
    verdict = _verdict(good, request_patient)
    assert verdict.accepted, verdict.violations


def _only_rules(request, good, segment, en, es=None):
    text = _segment(good, segment)["text"]
    text["en"], text["es"] = en, es or text["es"]
    return _verdict(good, request).rules


def test_a_sentence_of_allowed_words_must_still_be_a_reviewed_one(good, request_patient):
    """Allowed words can form a sentence that hints at something. The sentence is the unit."""
    start = "{{name:s1}}: {{tier:s1}}. {{state:s1}}. "
    for sentence in (
        "The scan shows it the way it is made to be.",
        "This shape is here because of what the images are.",
        "This shape comes from the images of your scan?",
    ):
        assert _only_rules(request_patient, good, "s1", start + sentence) == {"unreviewed_sentence"}


@pytest.mark.parametrize("start", ["Reason: {{reasons:s2}}", "The label is {{state:s2}}, because {{reasons:s2}}"])
def test_no_cause_can_be_added_to_a_reason(good, request_patient, start):
    en = "{{name:s2}}: {{tier:s2}}. {{state:s2}}. " + start
    rules = _only_rules(request_patient, good, "s2", en + ", because of the method used to take the scan.")
    assert rules == {"unreviewed_word"}
    rules = _only_rules(
        request_patient, good, "s2",
        "{{name:s2}}: {{tier:s2}}. {{state:s2}}: {{reasons:s2}}, because of the method used to make the images.",
    )
    assert rules == {"unreviewed_sentence"}


def test_a_summary_cannot_give_a_structure_another_state(good, request_patient):
    """s1 is consistent and s4 is not reliable; both of these texts say the opposite."""
    named = (
        "This model has {{n:count_all}}. In it, {{n:count_not_reliable}}: {{name:s1}}, and "
        "{{n:count_consistent}}: {{name:s4}}. Then {{n:count_check_with_care}}. {{review}}."
    )
    assert "placeholder_not_allowed" in _only_rules(request_patient, good, "summary", named)
    typed = (
        "The model covers {{n:count_all}}: {{n:count_consistent}}, {{n:count_check_with_care}} "
        "and {{n:count_not_reliable}}: liver. {{review}}."
    )
    assert _only_rules(request_patient, good, "summary", typed) == {"wrong_structure"}


def test_the_writer_is_given_the_sentences_the_checker_accepts(request_patient):
    listed = load("sentences.json")
    assert "NEEDS CLINICAL AND LEGAL REVIEW" in listed["_status"]
    for section in ("summary", "acquisition", "structure"):
        for language in ("en", "es"):
            assert all(f"- {s}" in request_patient.system for s in listed[section][language])


def test_the_reviewed_sentences_use_only_the_reviewed_words():
    listed = load("sentences.json")
    for section in ("summary", "acquisition", "structure"):
        for language in ("en", "es"):
            allowed = set(load("allowed_words.json")[language])
            for sentence in listed[section][language]:
                typed = re.sub(r"\{\{[a-z_]+\}\}|3D", " ", sentence)
                assert set(words(typed)) <= allowed, sentence


def test_the_vocabulary_holds_no_forbidden_word():
    terms = load("forbidden_terms.json")
    numbers = load("number_words.json")
    sides = load("side_terms.json")
    for language in ("en", "es"):
        allowed = load("allowed_words.json")[language]
        lists = [c[language] for c in terms["categories"].values()]
        lists += [numbers[language], numbers["units"], sides["left"], sides["right"]]
        assert [hit for terms_ in lists for w in allowed for hit in find_terms(terms_, [w])] == []
        assert anatomy_groups(allowed) == {}
        assert not set(allowed) & set(load("function_words.json")["negators"])


def test_word_lists_are_marked_as_not_reviewed():
    for name in ("allowed_words.json", "forbidden_terms.json"):
        assert "NEEDS CLINICAL AND LEGAL REVIEW" in load(name)["_status"]


def test_languages_that_name_different_sides_disagree(good, request_patient):
    s1 = _segment(good, "s1")
    s1["text"]["en"] += " It is on the left."
    s1["text"]["es"] += " Está a la derecha."
    verdict = _verdict(good, request_patient)
    # The English side is the right one, so there only the sentence itself is refused.
    assert verdict.rules == {"side", "language_disagreement", "unreviewed_sentence"}


def test_an_answer_to_another_request_is_rejected(good, request_patient):
    verdict = check(ExplainResponse.model_validate(good), request_patient)
    assert verdict.rules == {"request_mismatch"}


def test_a_missing_or_extra_language_is_rejected(good, request_patient):
    del _segment(good, "s1")["text"]["es"]
    assert _verdict(good, request_patient).rules == {"languages"}


@pytest.mark.parametrize("audience", ["patient", "clinician"])
@pytest.mark.parametrize("languages", [("en", "es"), ("es",), ("en",)])
def test_templates_pass_the_checker(facts, audience, languages):
    request = build_request(facts, audience=audience, languages=languages)
    verdict = check(TemplateProvider().complete(request), request)
    assert verdict.accepted, verdict.violations


def test_templates_pass_with_an_empty_report(report):
    report.structures = []
    report.study_gates = []
    for audience in ("patient", "clinician"):
        request = build_request(build_facts(report), audience=audience)
        verdict = check(TemplateProvider().complete(request), request)
        assert verdict.accepted, verdict.violations


def test_the_name_already_carries_the_side_when_the_report_gives_it_apart(report):
    report.structures[0].name_en = "thigh bone"
    report.structures[0].name_es = "fémur"
    wording = build_request(build_facts(report)).placeholders["name:s1"]
    assert wording == {"en": "thigh bone (left side)", "es": "fémur (lado izquierdo)"}


def test_fill_is_a_single_pass_and_handles_capitals():
    wording = {
        "name:s1": {"en": "liver {{notice}}", "es": ""},
        "state:s1": {"en": "Check with care", "es": ""},
        "notice": {"en": "NOTICE", "es": ""},
    }
    assert fill("{{name:s1}}: {{state:s1}}. “{{state:s1}}”", wording, "en") == (
        "Liver {{notice}}: check with care. “Check with care”"
    )


@pytest.mark.parametrize("quotes", [False, True])
def test_a_state_after_is_reads_as_a_quoted_label(good, request_patient, quotes):
    """"La indicación es concuerda con las imágenes" is no Spanish."""
    label = {"en": "“{{state:s1}}”", "es": "«{{state:s1}}»"}
    said = {
        "en": "{{name:s1}}. The label for this shape is LABEL. How this shape was made: {{tier:s1}}.",
        "es": "{{name:s1}}. La indicación para esta forma es LABEL. "
        "Cómo se obtuvo esta forma: {{tier:s1}}.",
    }
    text = {k: v.replace("LABEL", label[k] if quotes else "{{state:s1}}") for k, v in said.items()}
    _segment(good, "s1")["text"] = text
    verdict = _verdict(good, request_patient)
    assert verdict.accepted, verdict.violations
    wording = request_patient.placeholders
    assert fill(text["es"], wording, "es") == (
        "Fémur izquierdo. La indicación para esta forma es «Concuerda con las imágenes». "
        "Cómo se obtuvo esta forma: medición a partir de su estudio."
    )
    assert "is “Consistent with the images”. How" in fill(text["en"], wording, "en")


def test_every_required_fact_of_a_structure_has_a_reviewed_sentence(request_patient):
    listed = load("sentences.json")["structure"]
    spec = next(s for s in request_patient.segments if s.structure_id == "s2")
    for kind in {p.split(":")[0] for p in spec.required}:
        for language in ("en", "es"):
            assert any("{{" + kind + "}}" in s for s in listed[language]), (kind, language)
