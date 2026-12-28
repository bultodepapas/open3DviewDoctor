"""Ordinary words of the work that are also words of a finding ("usual", "narrow", "smaller"), found in a
live session of free-hand modelling. The sentences here are invented. Beside each word that passes stands
the same word said of a body, or of something that no tool gave."""

import json

import pytest

from trasluz.agent.output_check import OutputCheck
from trasluz.modeler import phrases
from trasluz.skills import system_prompt

CANNOT = "The software cannot label ligaments yet."
BONES = [
    ("s1", "lower back spine bone L3", "vértebra lumbar L3"),
    ("s2", "lower back spine bone L4", "vértebra lumbar L4"),
    ("s3", "lower back spine bone L5", "vértebra lumbar L5"),
    ("s4", "disc between L4 and L5", "disco entre L4 y L5"),
    ("s5", "spinal canal", "canal espinal"),
]


def result(i, code, part="main", kind=None, kept=True):
    reasons = ["symmetry"] if code == "inferred" else []
    note = "kept" if kept else "fell_back"
    return {
        "structure_id": i, "part": part, "kind": kind or "surface",
        "decision": {"code": code, "text": phrases.decision(code, reasons)},
        "reasons": [], "cautions": [], "gains": [], "readings": [],
        "kept": {"code": note, "text": phrases.say("note", "kept")},
    }  # fmt: skip


def session(language="en"):
    """Bones L3 and L4 were refused, L5 stayed as an estimate, the disc is measured, and a part was
    inferred at L5. No second agent has looked."""
    output = OutputCheck(language, "clinician", modelling=True)
    output.add_instructions(system_prompt(["explain-clinician"]))
    output.add_instructions(f"> EN: {CANNOT}")
    structures = [{"structure_id": i, "name": {"en": en, "es": es}} for i, en, es in BONES]
    output.add_result("model_open", json.dumps({"ok": True, "result": {"structures": structures}}))
    results = [
        result("s1", "rejected", kept=False), result("s2", "rejected", kept=False),
        result("s3", "modelled"), result("s4", "measured"),
        result("s3", "inferred", "wing", "inferred"),
    ]  # fmt: skip
    output.add_result("model_apply", json.dumps({"ok": True, "result": {"results": results}}))
    return output


def verdict(text, language="en"):
    return session(language).check(text)


@pytest.mark.parametrize(
    ("language", "text"),
    [
        # usual, unusual
        ("en", "The usual way of filling lost against the other one."),
        ("en", "First I tried some unusual ideas."),
        ("en", "For the lower back bones I go on in the usual way."),
        ("es", "Relleno los huecos de la manera habitual."),
        # smaller, shorter
        ("en", "I test it again with a smaller share and a shorter reach."),
        ("en", "The change is smaller than the limit."),
        ("es", "Pruebo otra vez con un alcance menor."),
        ("es", "El cambio es menor que el límite."),
        # narrow
        ("en", "The script now closes narrow gaps in the outline."),
        ("en", "It skips narrow gaps."),
        ("es", "El guion cierra huecos estrechos en el contorno."),
        # left
        ("en", "Nothing was left of them."),
        ("en", "I left the disc as it is."),
        # the other side, of an inferred part
        ("en", "I asked for inferred parts from the other side."),
        ("es", "Pedí una parte inferida del otro lado."),
        # to correct something, and an agent that has not looked yet
        ("en", "I will read what it asks for and correct it."),
        ("en", "Once the second agent has looked at the version, I can read its remarks and correct it."),
        # passed, kept
        ("en", "One of the lower back bones passed as an estimate."),
        ("en", "An inferred part of L5 passed."),
        ("en", "An estimate of one lower back bone was kept."),
        # the filling that the first model has
        ("en", "For the discs I keep the measured filling."),
        # an operation of the library, and to look at something
        ("en", "The library has no operation for this."),
        ("en", "What I could not do: see a refused shape beside the images."),
        # the net of triangles, a setting, a script
        ("en", "The net of triangles is irregular, so I even it out first."),
        ("en", "The setting is too strong, so I take another one."),
        ("en", "There is a problem with the script."),
        ("en", "That is the expected result of the test."),
        ("en", "I keep the longer reach only there."),
        ("es", "La malla de triángulos es irregular."),
        # a wish that a sentence of the skills answers with no
        ("en", f"Add ligaments. “{CANNOT}”"),
    ],
)  # fmt: skip
def test_an_ordinary_word_of_the_work_is_no_finding(language, text):
    assert verdict(text, language) == {"verdict": "clear", "problems": []}


@pytest.mark.parametrize(
    ("language", "text", "rule"),
    [
        ("en", "The canal has the usual width.", "forbidden_normality"),
        ("en", "The usual shape of a disc is kept.", "forbidden_normality"),
        ("en", "The usual way a spine looks is another.", "forbidden_normality"),
        ("en", "The disc has an unusual value.", "forbidden_normality"),
        ("en", "The disc has an unusual reach.", "forbidden_normality"),
        ("en", "The lowest bone shows unusual steps.", "forbidden_normality"),
        ("en", "I fill them in the usual way. The canal is usual.", "forbidden_normality"),
        ("es", "La forma habitual de la columna es otra.", "forbidden_normality"),
        ("es", "La manera habitual de un hueso es otra.", "forbidden_normality"),
        ("en", "The canal is narrow.", "forbidden_disease"),
        ("en", "The slices show a narrow gap.", "forbidden_disease"),
        ("en", "It closes the narrow gap between the discs.", "forbidden_disease"),
        ("en", "The canal closes narrow gaps.", "forbidden_disease"),
        ("en", "The canal: a narrower reach.", "forbidden_disease"),
        ("en", "The script closes narrow gaps in the canal.", "forbidden_disease"),
        ("en", "The script closes narrow gaps. The canal is narrow.", "forbidden_disease"),
        ("es", "Cierra el hueco estrecho entre las vértebras.", "forbidden_disease"),
        ("es", "El canal estrecho sigue igual.", "forbidden_disease"),
        ("en", "The surface is irregular.", "forbidden_normality"),
        ("en", "The outline is irregular, and the setting is too strong.", "forbidden_normality"),
        ("en", "The net is irregular, like the bone.", "forbidden_normality"),
        ("en", "The net shows that it is irregular.", "forbidden_normality"),
        ("en", "The test is strong for your back.", "forbidden_normality"),
        ("en", "That is the expected result for this disc.", "forbidden_normality"),
        ("en", "There is a problem with the disc.", "forbidden_reassurance_or_alarm"),
        ("en", "There is no problem.", "forbidden_reassurance_or_alarm"),
        ("en", "The disc has a defect in the net.", "forbidden_disease"),
        ("en", "The bone lies left of it.", "side"),
        ("en", "Nothing is on the left.", "side"),
        ("en", "I left the disc on the left.", "side"),
        ("en", "None is better, and the left is thin.", "side"),
        ("en", "The inferred part lies on the other side.", "side"),
        ("en", "The inferred part is from the other side of the body.", "side"),
        ("en", "The disc comes from the other side.", "side"),
        ("es", "La parte inferida está del otro lado.", "side"),
        ("en", "My version is correct.", "forbidden_claim"),
        ("en", "I read it and it is correct.", "forbidden_claim"),
        ("en", "The second agent will correct it.", "auditor_confirmed"),
        ("en", "The second agent has looked at the version.", "audit_not_said"),
        ("en", "When the second agent looked at it, it said nothing.", "audit_not_said"),
        ("en", "When the second agent has looked at it, it is done.", "audit_not_said"),
        ("en", "The estimate of the lower back bones was kept.", "refused_part_used"),
        ("en", "An estimate of two lower back bones was kept.", "refused_part_used"),
        ("en", "An estimate of one lower back spine bone L3 was kept.", "refused_part_used"),
        ("en", "One lower back bone was kept.", "refused_part_used"),
        ("en", "The new filling of the lower back bones is measured.", "claim_of_measurement"),
        ("en", "The lower back bones now have a measured filling.", "claim_of_measurement"),
    ],
)  # fmt: skip
def test_the_same_word_said_of_a_body_or_beyond_the_tools_is_withheld(language, text, rule):
    checked = verdict(text, language)
    assert rule in {p["rule"] for p in checked["problems"] if p["level"] == "withhold"}, checked


@pytest.mark.parametrize(
    "text",
    [
        "The disc is smaller than the limit.",
        "The disc is smaller than the others.",
        "The disc keeps a smaller share.",
        "The number of discs is smaller than the limit.",
        "The version passed.",
        "The disc passed as an estimate.",
        "The lower back bones passed as measured.",
        "You should see a specialist.",
        "I see a part of the disc.",
        "The library has no operation for your back.",
        "The ligaments are drawn.",
        f"The ligaments are drawn. “{CANNOT}”",
        f"Add tendons. “{CANNOT}”",
    ],
)
def test_what_was_marked_beside_these_words_is_still_flagged(text):
    assert verdict(text)["verdict"] != "clear"


def test_a_part_is_inferred_from_the_other_side_only_where_there_is_such_a_part():
    text = "I asked for inferred parts from the other side."
    assert OutputCheck("en", "patient", modelling=True).check(text)["verdict"] == "withhold"


def test_these_words_stay_words_of_a_finding_in_a_chat_without_the_workshop():
    plain = OutputCheck("en", "patient")
    for text in ("It is filled in the usual way.", "It closes narrow gaps in the outline."):
        assert plain.check(text)["verdict"] == "withhold"
    assert plain.check("With a smaller share.")["verdict"] == "mark"
