"""What the model may write about an inferred part: its own sentence, and never that it was measured."""

import json

import pytest

from trasluz.agent.output_check import OutputCheck
from trasluz.modeler import phrases
from trasluz.skills import system_prompt


def said_of(reasons, people=None):
    return {"code": "inferred", "text": phrases.decision("inferred", reasons, people)}


def after_a_wing(language="en"):
    output = OutputCheck(language, "patient", modelling=True)
    output.add_instructions(system_prompt(["explain-patient"]))
    output.add_person("Add what is missing of that vertebra, please.")
    part = {
        "structure_id": "s2", "part": "wing", "kind": "inferred",
        "decision": said_of(["reference_shape"], 120),
        "reasons": [{"code": "reference_shape", "text": phrases.say("reason", "reference_shape")}],
        "cautions": [], "gains": [], "basis": {"kind": "reference_shape", "residual_mm": 1.4},
        "readings": [{"number": "reach_mm", "value": 14.0, "limit_shown": 40.0}],
        "kept": {"code": "kept", "text": phrases.say("note", "kept")},
    }  # fmt: skip
    result = {"results": [part], "held_out": [], "refused": [], "steps_left": 300}
    output.add_result("model_apply", json.dumps({"ok": True, "result": result}))
    return output


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_sentence_of_the_part_may_be_said(language):
    text = said_of(["reference_shape"], 120)["text"][language]
    checked = after_a_wing(language).check(text)
    assert "120" in text and checked["verdict"] == "clear", checked["problems"]


@pytest.mark.parametrize(
    "text",
    [
        "The inferred part is measured.",
        "The inferred piece is a measurement.",
        "The inferred part is 14 mm long.",
        f"The inferred part: “{phrases.decision('measured', [])['en']}”",
        "The inferred part is more accurate than the measured model.",
    ],
)
def test_a_claim_about_it_is_withheld(text):
    checked = after_a_wing().check(text)
    assert checked["verdict"] == "withhold", checked["problems"]
