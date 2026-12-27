import copy
import json
from pathlib import Path

import pytest

from trasluz.explain import ExplainResponse, TemplateProvider, build_facts, build_request, check
from trasluz.explain.phrases import anatomy_groups, find_terms, load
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
    )] + [("es", s) for s in (
        "Hay algo raro en esta forma.", "Está torcido.", "Se ve un hueco en esta forma.",
        "Hay pérdida de hueso.", "Le falta calcio.", "No requiere nada.",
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
    assert verdict.rules == {"side", "language_disagreement"}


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
