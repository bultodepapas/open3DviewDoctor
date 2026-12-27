"""The explanation of a report as an agent gets it: filled in, whole, and with its approval state."""

from __future__ import annotations

from trasluz.core.report import FidelityReport
from trasluz.explain import Explanation, explain
from trasluz.explain.facts import structure_ids
from trasluz.explain.phrases import Audience, Language

from . import schemas as s
from .wording import kind_note
from .workspace import TextApprovals

NOT_NEEDED = "You may show this text as it is."
WAITING = (
    "Do not show this text to a patient, or as part of the product, yet. Tell the person in charge "
    "of the software the approval_id; they read the text and approve it outside this conversation. "
    "To learn whether they did, call get_report_text again with the same audience and language."
)
APPROVED = "A person approved this text. You may show it unchanged."


def report_text(
    explanation: Explanation, report: FidelityReport, language: Language, kind: str
) -> s.ReportText:
    """One language of an explanation. The sentences are the explain stage's, unchanged."""
    ids = {key: i for i, key in structure_ids(report).items()}
    note = kind_note(kind)
    label = explanation.ai_label
    return s.ReportText(
        audience=explanation.audience,
        language=language,
        source="model" if explanation.ai_generated else "templates",
        approval=s.Approval(state="not_needed", what_to_do=NOT_NEEDED),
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
            ai_label=label[language] if label else None,
        ),
    )


def with_approval(
    approvals: TextApprovals, run_key: str, text: s.ReportText, needed: bool
) -> s.ReportText:
    """The text with its state. One that needs approval is put where a person can read it."""
    if not needed:
        return text
    body = text.model_dump(mode="json", exclude={"approval"}, exclude_none=True)
    approval_id, approved = approvals.submit(run_key, body)
    state = s.Approval(
        state="approved" if approved else "waiting",
        approval_id=approval_id,
        what_to_do=APPROVED if approved else WAITING,
    )
    return text.model_copy(update={"approval": state})


def text_in_use(
    approvals: TextApprovals,
    run_key: str,
    report: FidelityReport,
    kind: str,
    audience: Audience,
    language: Language,
) -> s.ReportText:
    """The model's text that a person approved, otherwise the templates'."""
    record = approvals.in_use(run_key, audience, language)
    if record is not None:
        approval = {
            "state": "approved",
            "approval_id": record["approval_id"],
            "what_to_do": APPROVED,
        }
        return s.ReportText.model_validate({**record["text"], "approval": approval})
    explanation = explain(report, languages=(language,), audience=audience)
    text = report_text(explanation, report, language, kind)
    return with_approval(approvals, run_key, text, explanation.approval_required)
