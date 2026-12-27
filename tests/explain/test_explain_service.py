import json

import pytest

from trasluz.core.report import NOTICE_EN, NOTICE_ES, FidelityReport
from trasluz.explain import (
    ExchangePending,
    ExplainResponse,
    FileExchangeProvider,
    TemplateProvider,
    explain,
    finish_exchange,
    prepare_exchange,
)
from trasluz.explain.audit import read_log
from trasluz.explain.service import AUDIT_FILE


@pytest.fixture
def report_path(report, tmp_path):
    path = tmp_path / "study" / "report.json"
    path.parent.mkdir()
    report.save(path)
    return path


def _answer(exchange, answer):
    request = json.loads((exchange / "request.json").read_text(encoding="utf-8"))
    body = answer | {"request_id": request["request_id"]}
    (exchange / "response.json").write_text(
        json.dumps(body, ensure_ascii=False), encoding="utf-8"
    )


class Broken:
    name = "broken"
    external = False

    def complete(self, request):
        raise TimeoutError("no answer")


def test_template_text_for_the_patient(report):
    result = explain(report)
    assert not result.ai_generated
    assert result.ai_label is None
    assert result.approval_required
    assert result.text("structure", "en", "femur_left") == (
        "Left thigh bone: measured from your scan. Consistent with the images."
    )
    assert result.text("structure", "es", "femur_right") == (
        "Fémur derecho: medición con vacíos rellenados. Revisar con cuidado: "
        "llega al borde del estudio, así que puede faltar una parte."
    )
    assert result.text("structure", "en", "kidney_left").startswith(
        "Left kidney: not reliable, not shown: the comparison"
    )
    assert result.text("notice", "en") == NOTICE_EN
    assert result.text("notice", "es") == NOTICE_ES
    assert result.text("not_assessed", "es").startswith("No se evaluó: ")
    assert "{{" not in result.model_dump_json()


def test_template_text_for_the_clinician_has_the_measurements(report):
    result = explain(report, audience="clinician")
    # 1 482 700 mm³ is 1482.7 cm³, shown with three significant figures.
    assert "about 1480 cm³" in result.text("structure", "en", "liver")
    assert "0,4 mm" in result.text("structure", "es", "femur_left")
    assert "cm³" not in result.text("structure", "en", "kidney_left")
    assert "only the part inside the scan" in result.text("structure", "en", "femur_right")
    assert "0.5 × 0.5 × 4.4 mm" in result.text("acquisition", "en")


def test_the_study_line_says_which_checks_it_covers(report):
    """"Anatomical rules: not run" for the study beside "passed" for a structure reads as a
    contradiction unless the study's line says that it leaves the structures' checks out."""
    text = explain(report, audience="clinician")
    assert "only the checks that cover the scan as a whole" in text.text("acquisition", "en")
    assert "solo las comprobaciones del estudio en conjunto" in text.text("acquisition", "es")


def test_file_exchange_round_trip(report_path, tmp_path, good):
    exchange = tmp_path / "exchange"
    prepare_exchange(report_path, exchange)
    with pytest.raises(ExchangePending):
        finish_exchange(report_path, exchange)
    _answer(exchange, good)
    result = finish_exchange(report_path, exchange)
    assert not result.fallback, result.violations
    assert result.ai_generated
    assert set(result.ai_label) == {"en", "es"}
    assert result.approval_required
    assert result.model == "hand-written"
    assert result.text("structure", "en", "femur_left") == (
        "Left thigh bone: measured from your scan. "
        "The label for this shape is “Consistent with the images”."
    )
    log = read_log(report_path.parent / AUDIT_FILE)
    assert [e["event"] for e in log] == ["request", "response"]
    assert log[0]["external"]
    assert log[0]["payload"] == json.loads((exchange / "request.json").read_text("utf-8"))
    assert log[1]["model"] == "hand-written"
    assert log[1]["response"]["segments"]
    assert log[1]["verdict"]["accepted"]


def test_a_rejected_answer_falls_back_to_the_templates(report_path, report, tmp_path, good):
    exchange = tmp_path / "exchange"
    prepare_exchange(report_path, exchange)
    good["segments"][2]["text"]["en"] += " It looks normal."
    _answer(exchange, good)
    result = finish_exchange(report_path, exchange)
    assert result.fallback
    assert not result.ai_generated
    assert result.rejected_provider == "file-exchange"
    assert [(v.rule, v.structure_id, v.language) for v in result.violations] == [
        ("forbidden_normality", "s1", "en")
    ]
    assert result.segments == explain(report).segments
    log = read_log(report_path.parent / AUDIT_FILE)
    assert [(e["event"], e["provider"]) for e in log] == [
        ("request", "file-exchange"), ("response", "file-exchange"),
        ("request", "templates"), ("response", "templates"),
    ]
    assert not log[1]["verdict"]["accepted"]


@pytest.mark.parametrize(
    "raw",
    ["", "not json", "[]", '```json\n{"request_id": "x"}\n```',
     '{"request_id": "x", "model": "m", "segments": [], "approved": true}',
     '{"request_id": "x", "request_id": "y", "model": "m", "segments": []}',
     '{"request_id": "x", "model": "<script>", "segments": []}', "[" * 100_000],
)
def test_an_answer_with_the_wrong_shape_falls_back(report_path, tmp_path, raw):
    exchange = tmp_path / "exchange"
    prepare_exchange(report_path, exchange)
    (exchange / "response.json").write_text(raw, encoding="utf-8")
    result = finish_exchange(report_path, exchange)
    assert result.fallback
    assert [v.rule for v in result.violations] == ["schema"]
    assert read_log(report_path.parent / AUDIT_FILE)[1]["response"] == raw


def test_what_was_sent_is_logged_before_any_answer(report_path, tmp_path):
    prepare_exchange(report_path, tmp_path / "exchange")
    (entry,) = read_log(report_path.parent / AUDIT_FILE)
    assert entry["event"] == "request"
    assert entry["payload"]["facts"]["structures"][2]["name_en"] == "liver"
    assert "FREE-TEXT" not in json.dumps(entry)


def test_an_edited_request_file_does_not_change_the_facts(report_path, tmp_path, good):
    exchange = tmp_path / "exchange"
    path = prepare_exchange(report_path, exchange)
    stored = json.loads(path.read_text(encoding="utf-8"))
    stored["request_id"] = "0" * 16
    stored["facts"]["structures"][0]["side"] = "right"
    path.write_text(json.dumps(stored), encoding="utf-8")
    _answer(exchange, good)
    result = finish_exchange(report_path, exchange)
    assert [v.rule for v in result.violations] == ["request_mismatch"]


def test_a_failing_provider_does_not_stop_the_pipeline(report):
    result = explain(report, provider=Broken())
    assert result.fallback
    assert [v.rule for v in result.violations] == ["provider_error"]


def test_an_external_provider_needs_the_audit_log(report, tmp_path):
    with pytest.raises(ValueError, match="audit_log"):
        explain(report, provider=FileExchangeProvider(tmp_path))


def test_the_file_provider_works_through_explain(report, tmp_path, good):
    provider = FileExchangeProvider(tmp_path / "exchange")
    log = tmp_path / "audit.jsonl"
    with pytest.raises(ExchangePending):
        explain(report, provider=provider, audit_log=log)
    _answer(provider.exchange_dir, good)
    assert explain(report, provider=provider, audit_log=log).ai_generated


def test_a_used_exchange_directory_is_not_reused(report_path, tmp_path, good):
    exchange = tmp_path / "exchange"
    prepare_exchange(report_path, exchange)
    _answer(exchange, good)
    with pytest.raises(FileExistsError):
        prepare_exchange(report_path, exchange)


def test_the_instructions_are_self_sufficient(report_path, tmp_path):
    exchange = tmp_path / "exchange"
    request = json.loads(prepare_exchange(report_path, exchange).read_text(encoding="utf-8"))
    text = (exchange / "INSTRUCTIONS.md").read_text(encoding="utf-8")
    for needed in ("response.json", request["request_id"], "patient", "{{name:s1}}", "allowed_words"):
        assert needed in text
    for spec in request["segments"]:
        for name in spec["required"] + spec["optional"]:
            assert set(request["placeholders"][name]) == {"en", "es"}


def test_requests_and_explanations_are_reproducible(report, tmp_path):
    first, second = explain(report), explain(report)
    assert first == second
    path = tmp_path / "explanation.json"
    first.save(path)
    assert type(first).model_validate_json(path.read_text(encoding="utf-8")) == first
    # The time a report was written is not part of the facts.
    other = FidelityReport.model_validate(
        report.model_dump() | {"created_at": "2001-01-01T00:00:00Z"}
    )
    assert explain(other).request_id == first.request_id


def test_response_model_matches_the_provider_protocol(request_patient):
    response = TemplateProvider().complete(request_patient)
    assert ExplainResponse.model_validate_json(response.model_dump_json()) == response
