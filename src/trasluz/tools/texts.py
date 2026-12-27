"""The explanation of a report as an agent gets it: filled in, whole, and with its approval state."""

from __future__ import annotations

from trasluz.core.report import FidelityReport
from trasluz.explain import Explanation, build_facts, explain
from trasluz.explain.facts import structure_ids
from trasluz.explain.phrases import Audience, Language

from . import schemas as s
from .wording import draft_note, fit, kind_note, modality, own
from .workspace import TextApprovals


def report_text(
    explanation: Explanation, report: FidelityReport, language: Language, kind: str, made: bool
) -> s.ReportText:
    """One language of an explanation. The sentences are the explain stage's; ``fit`` replaces
    the fixed phrases that do not hold for this kind of study."""
    ids = {key: i for i, key in structure_ids(report).items()}
    note = kind_note(kind)
    draft = draft_note() if not explanation.ai_generated else None
    label = explanation.ai_label
    text = s.ReportText(
        audience=explanation.audience,
        language=language,
        source="model" if explanation.ai_generated else "templates",
        approval=s.Approval(state="not_needed", what_to_do=own("text_approval", "not_needed")),
        summary=explanation.text("summary", language),
        limits=explanation.text("acquisition", language),
        structures=[
            s.StructureText(structure_id=ids[x.structure_key], text=x.text[language])
            for x in explanation.segments
            if x.section == "structure"
        ],
        shared=s.Shared(
            not_assessed=explanation.text("not_assessed", language),
            notice=explanation.text("notice", language),
            kind_note=note[language] if note else None,
            draft_note=draft[language] if draft else None,
            ai_label=label[language] if label else None,
        ),
    )
    return fit(text, kind, made, modality(build_facts(report)))


def with_approval(approvals: TextApprovals, run_key: str, text: s.ReportText) -> s.ReportText:
    """The text with its state. A text that a model wrote is put where a person can read it.

    Fixed wording needs no approval per study: its phrase set is reviewed once, and until then
    every text carries ``draft_note`` (decision 29).
    """
    if text.source == "templates":
        return text
    body = text.model_dump(mode="json", exclude={"approval"}, exclude_none=True)
    approval_id, approved = approvals.submit(run_key, body)
    state = "approved" if approved else "waiting"
    approval = s.Approval(
        state=state, approval_id=approval_id, what_to_do=own("text_approval", state)
    )
    return text.model_copy(update={"approval": approval})


def text_in_use(
    approvals: TextApprovals,
    run_key: str,
    report: FidelityReport,
    kind: str,
    made: bool,
    audience: Audience,
    language: Language,
) -> s.ReportText:
    """The model's text that a person approved, otherwise the templates'."""
    record = approvals.in_use(run_key, audience, language)
    if record is not None:
        approval = {
            "state": "approved",
            "approval_id": record["approval_id"],
            "what_to_do": own("text_approval", "approved"),
        }
        return s.ReportText.model_validate({**record["text"], "approval": approval})
    explanation = explain(report, languages=(language,), audience=audience)
    return report_text(explanation, report, language, kind, made)
