"""The whole explanation in one call, texts a model wrote, and what a person must approve."""

import json

import pytest
from test_tools_calls import _answer
from tools_helpers import OPEN, build, ok

from trasluz.explain import explain
from trasluz.tools import TextApprovals, wording
from trasluz.tools.admin import main as admin
from trasluz.tools.handlers import explain_rules


def text_of(registry, report_id, language="es", audience="patient"):
    args = {"report_id": report_id, "language": language, "audience": audience}
    return ok(registry.call("get_report_text", args))["text"]


def fitted(text):
    """As tools/resources/phrases.json fits the fixed phrases to a test object."""
    for old, new in (
        ("the images of your scan", "the images of this test object"),
        ("las imágenes de su estudio", "las imágenes de este objeto de prueba"),
        ("from your scan", "from the images"),
        ("a partir de su estudio", "a partir de las imágenes"),
        ("other modality", "kind of scan not stated"),
        ("otra modalidad", "tipo de estudio no indicado"),
    ):
        text = text.replace(old, new)
    return text


@pytest.mark.parametrize("language", ["en", "es"])
@pytest.mark.parametrize("audience", ["patient", "clinician"])
def test_the_whole_text_is_the_explain_stages_and_shared_parts_come_once(built, language, audience):
    registry, (complete, _) = built
    out = text_of(registry, complete["report_id"], language, audience)
    run = registry.session.resolve("rp", complete["report_id"])
    expected = explain(registry.workspace.report(run), languages=(language,), audience=audience)
    # The explain stage's words, but for "your scan": this is a test object.
    assert out["summary"] == fitted(expected.text("summary", language))
    assert out["limits"] == fitted(expected.text("acquisition", language))
    written = [x.text[language] for x in expected.segments if x.section == "structure"]
    assert [x["text"] for x in out["structures"]] == [fitted(x) for x in written]
    notice = expected.text("notice", language)
    assert json.dumps(out, ensure_ascii=False).count(notice) == 1
    # Fixed wording needs no approval, whoever reads it, but says that it is a draft (decision 29).
    assert out["approval"]["state"] == "not_needed" and "approval_id" not in out["approval"]
    assert out["shared"]["draft_note"] == wording.own("draft_note")[language]
    assert not TextApprovals(registry.workspace).records()


def test_the_draft_line_goes_when_the_phrases_were_reviewed(built, monkeypatch):
    registry, (complete, _) = built
    reviewed = {**wording._load(), "_reviewed": "2027-01-31, docs/reviews/phrases.md"}
    monkeypatch.setattr(wording, "_load", lambda: reviewed)
    assert "draft_note" not in text_of(registry, complete["report_id"])["shared"]


def test_a_models_text_is_used_only_after_a_person_approved_it(one_study, capsys):
    registry = one_study()
    report_id = build(registry)["report_id"]
    first = submit(registry, report_id, "patient")["texts"][0]
    approval = first["approval"]
    assert approval["state"] == "waiting" and "draft_note" not in first["shared"]
    assert "no lo aprueba" in approval["what_to_do"]["es"]  # a message in the chat
    root = str(registry.workspace.root)
    assert admin(["show", root, approval["approval_id"]]) == 0
    assert first["summary"] in capsys.readouterr().out
    assert admin(["approve", root, approval["approval_id"]]) == 0
    used = text_of(registry, report_id)
    assert (used["approval"]["state"], used["source"]) == ("approved", "model")
    # One approval covers this language only.
    assert text_of(registry, report_id, "en")["source"] == "templates"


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
    only_first = ("rules", "approved_by")  # the open one, not a new one
    assert {k: v for k, v in first.items() if k not in only_first} == again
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


def test_the_request_shows_the_words_that_fit_the_study(one_study):
    registry = one_study()
    report_id = build(registry)["report_id"]
    args = {"report_id": report_id, "audience": "patient"}
    request = ok(registry.call("explain_request", args))
    shown = request["placeholders"]
    assert shown["modality"] == {
        "en": "kind of scan not stated",
        "es": "tipo de estudio no indicado",
    }
    assert "su médico" not in shown["not_assessed"]["es"]
    assert "your clinician" not in shown["not_assessed"]["en"]
    # The sentences to copy stay as the checker knows them, and the finished text fits again.
    rules = request["rules"]["instructions"]
    sentence = "Este modelo 3D se creó de forma automática a partir de las imágenes de su estudio."
    assert sentence in rules and "software puts the right words in its place" in rules
    answer = _answer(request)
    summary = answer["segments"][0]["text"]
    summary["es"] = f"{sentence} {summary['es']}"
    out = ok(
        registry.call(
            "explain_submit",
            {"report_id": report_id, "exchange_id": request["exchange_id"], "response": answer},
        )
    )
    assert out["accepted"], out["violations"]
    spanish = next(t for t in out["texts"] if t["language"] == "es")
    assert spanish["summary"].startswith(fitted(sentence))
    assert spanish["shared"]["not_assessed"] == shown["not_assessed"]["es"]
