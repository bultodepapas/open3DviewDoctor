"""The whole explanation in one call, texts a model wrote, and what a person must approve."""

import json

import pytest
from test_tools_calls import _answer
from tools_helpers import OPEN, build, ok

from trasluz.explain import explain
from trasluz.tools import TextApprovals
from trasluz.tools.admin import main as admin
from trasluz.tools.handlers import explain_rules


def text_of(registry, report_id, language="es", audience="patient"):
    args = {"report_id": report_id, "language": language, "audience": audience}
    return ok(registry.call("get_report_text", args))["text"]


@pytest.mark.parametrize("language", ["en", "es"])
@pytest.mark.parametrize("audience", ["patient", "clinician"])
def test_the_whole_text_is_the_explain_stages_and_shared_parts_come_once(built, language, audience):
    registry, (complete, _) = built
    out = text_of(registry, complete["report_id"], language, audience)
    run = registry.session.resolve("rp", complete["report_id"])
    expected = explain(registry.workspace.report(run), languages=(language,), audience=audience)
    assert out["summary"] == expected.text("summary", language)
    assert out["limits"] == expected.text("acquisition", language)
    written = [x.text[language] for x in expected.segments if x.section == "structure"]
    assert [x["text"] for x in out["structures"]] == written
    notice = expected.text("notice", language)
    assert json.dumps(out, ensure_ascii=False).count(notice) == 1
    assert out["approval"]["state"] == ("waiting" if audience == "patient" else "not_needed")


def test_a_patients_text_is_used_only_after_a_person_approved_it(one_study, capsys):
    registry = one_study()
    report_id = build(registry)["report_id"]
    first = text_of(registry, report_id)
    approval = first["approval"]
    assert "get_report_text" in approval["what_to_do"]  # how the agent learns of the decision
    root = str(registry.workspace.root)
    assert admin(["show", root, approval["approval_id"]]) == 0
    assert first["summary"] in capsys.readouterr().out
    assert admin(["approve", root, approval["approval_id"]]) == 0
    assert text_of(registry, report_id)["approval"]["state"] == "approved"
    # One approval covers this language only.
    assert text_of(registry, report_id, "en")["approval"]["state"] == "waiting"


def submit(registry, report_id, audience="clinician", spoil=""):
    base = {"report_id": report_id}
    request = ok(
        registry.call("explain_request", {**base, "audience": audience, "languages": ["es"]})
    )
    response = _answer(request)
    response["segments"][0]["text"]["es"] += spoil
    args = {**base, "exchange_id": request["exchange_id"], "response": response}
    return ok(registry.call("explain_submit", args))


def test_submitted_text_comes_back_filled_and_is_used_once_approved(one_study):
    registry = one_study()
    report_id = build(registry)["report_id"]
    out = submit(registry, report_id)
    assert out["accepted"]
    (text,) = out["texts"]
    assert "{{" not in json.dumps(text)
    assert (text["source"], text["language"], text["audience"]) == ("model", "es", "clinician")
    assert text["shared"]["ai_label"]
    assert {x["source"] for x in out["texts_in_use"]} == {"templates"}
    assert len(out["texts_in_use"]) == 4  # both audiences in both languages
    assert text_of(registry, report_id, "es", "clinician")["source"] == "templates"

    TextApprovals(registry.workspace).grant(text["approval"]["approval_id"])
    used = text_of(registry, report_id, "es", "clinician")
    assert (used["source"], used["summary"]) == ("model", text["summary"])
    assert text_of(registry, report_id, "en", "clinician")["source"] == "templates"
    one = {"report_id": report_id, "structure_id": "s2", "language": "es"}
    one = ok(registry.call("describe_structure", {**one, "audience": "clinician"}))
    assert (one["source"], one["text"]) == ("model", used["structures"][1]["text"])


def test_a_rejected_text_comes_back_as_the_templates(one_study):
    registry = one_study()
    report_id = build(registry)["report_id"]
    out = submit(registry, report_id, spoil=" Es normal.")
    assert not out["accepted"] and out["violations"]
    assert out["texts"][0] == text_of(registry, report_id, "es", "clinician")


def test_an_approved_text_that_was_changed_on_disk_is_not_used(one_study):
    registry = one_study()
    report_id = build(registry)["report_id"]
    approval = submit(registry, report_id)["texts"][0]["approval"]["approval_id"]
    TextApprovals(registry.workspace).grant(approval)
    path = registry.workspace.private / "texts" / f"{approval}.json"
    record = json.loads(path.read_text())
    record["text"]["summary"] = "Todo está bien."
    path.write_text(json.dumps(record))
    args = {"report_id": report_id, "language": "es", "audience": "clinician"}
    answer = registry.call("get_report_text", args)
    assert answer["error"]["code"] == "integrity_error"


# -- the rules are sent once -------------------------------------------------


def test_the_rules_come_once_per_session_or_when_asked_for(one_study):
    registry = one_study(OPEN)
    base = {"report_id": build(registry)["report_id"], "audience": "patient"}
    first = ok(registry.call("explain_request", {**base, "languages": ["es"]}))
    again = ok(registry.call("explain_request", {**base, "languages": ["es"]}))
    assert set(first["rules"]) == {"instructions", "allowed_words"}
    assert "rules" not in again
    assert {k: v for k, v in first.items() if k != "rules"} == again  # the open one, not a new one
    both = ok(registry.call("explain_request", {**base, "languages": ["en", "es"]}))
    assert list(both["rules"]["allowed_words"]) == ["en"]  # only what was not sent yet
    assert "instructions" not in both["rules"]
    asked = {**base, "languages": ["es"], "resend_rules": True}
    assert ok(registry.call("explain_request", asked))["rules"] == first["rules"]


def test_the_instructions_name_only_fields_that_are_there(one_study):
    text, rules_id = explain_rules()
    registry = one_study()
    base = {"report_id": build(registry)["report_id"], "audience": "patient"}
    request = ok(registry.call("explain_request", base))
    assert (request["rules"]["instructions"], request["rules_id"]) == (text, rules_id)
    assert "`facts`" not in text and "output_schema" not in text
    fields = set(request) | set(request["rules"]) | {k for s in request["segments"] for k in s}
    for name in ("segments", "placeholders", "required", "optional", "verbatim", "max_chars"):
        assert f"`{name}`" in text and name in fields
