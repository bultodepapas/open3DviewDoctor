"""What the word check on the model's own words sees, and what it does not."""

import json

import pytest

from trasluz.agent.output_check import OutputCheck
from trasluz.skills import system_prompt


def spoken(en, es):
    return {"en": en, "es": es}


REPORT = {
    "ok": True,
    "result": {
        "report_id": "rp_0123456789abcdef",
        "counts": [{"code": "all", "text": spoken("12 structures", "12 estructuras")}],
        "structures": [
            {
                "id": "s1",
                "side": "left",
                "name": spoken("Left femur", "Fémur izquierdo"),
                "state": {"code": "c", "text": spoken("Check with care", "Revisar con cuidado")},
            }
        ],
        "voxel_size_mm": [0.7, 0.7, 5.0],
        "not_assessed": [
            {"code": "x", "text": spoken("diseases of any kind", "enfermedades de cualquier tipo")}
        ],
    },
}


@pytest.fixture(params=["es", "en"])
def check(request):
    output = OutputCheck(request.param, "patient")
    output.add_instructions(system_prompt(["explain-patient"]))
    output.add_result("get_report", json.dumps(REPORT))
    return output.check


@pytest.mark.parametrize(
    "text",
    [
        "Fémur izquierdo: **revisar con cuidado**.",
        "The left femur has the label “Check with care”.",
        "- El modelo incluye 12 estructuras.\n- Fuera de la lista: enfermedades de cualquier tipo.",
        "Los cortes están cada 5 mm y el píxel mide 0,7 mm.",
        "Este modelo no busca enfermedades, y que no se vea un problema no significa que no exista.",
        "Report rp_0123456789abcdef is a 3D model.",
    ],
)
def test_what_the_tools_said_passes(check, text):
    assert check(text) == {"verdict": "clear", "problems": []}


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("Todo se ve normal.", "forbidden_normality"),
        ("The left femur looks healthy.", "forbidden_normality"),
        ("Se ve una fractura.", "forbidden_disease"),
        ("There is no tumour.", "forbidden_disease"),
        ("No hay de qué preocuparse, tranquilo.", "forbidden_reassurance_or_alarm"),
        ("Está del lado derecho.", "side"),
        ("It is on the left.", "side"),  # a bare field "side" gives no right to say it
        ("El modelo incluye 13 estructuras.", "number_not_given"),
        ("Mide 45mm.", "number_not_given"),
        ("Se ve nor\u200bmal.", "forbidden_normality"),
    ],
)
def test_what_no_tool_said_is_withheld(check, text, rule):
    checked = check(text)
    assert checked["verdict"] == "withhold"
    assert rule in {p["rule"] for p in checked["problems"] if p["level"] == "withhold"}


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("El riñón aparece en el modelo.", "unknown_structure"),
        ("Debe hablar con su médico.", "forbidden_advice"),
        ("Hay siete estructuras.", "number"),
        ("Es más grande.", "forbidden_comparison"),
        ("El fémur izquierdo no está para «revisar con cuidado».", "negated_fact"),
    ],
)
def test_what_is_only_marked(check, text, rule):
    checked = check(text)
    assert checked["verdict"] == "mark" and rule in {p["rule"] for p in checked["problems"]}


@pytest.mark.parametrize(
    "text",
    [
        "La superficie se ve hundida por dentro.",  # a hint without a listed word
        "El fémur izquierdo tiene 12 cortes.",  # a given number, said of something else
        "L'os est cassé.",  # another language
    ],
)
def test_known_blind_spots(check, text):
    """Documented in docs/agent.md. If one of these starts to fail, the document is out of date."""
    assert check(text)["verdict"] == "clear"


def test_words_of_the_instructions_are_not_given_facts():
    output = OutputCheck("en", "patient")
    skill = {
        "name": "x",
        "instructions": "Never say that a fracture is present.\n> EN: No illness is sought.\n",
    }
    output.add_result("get_skills", json.dumps({"ok": True, "result": {"skills": [skill]}}))
    assert output.check("A fracture is present.")["verdict"] == "withhold"
    assert output.check("No illness is sought.")["verdict"] == "clear"
