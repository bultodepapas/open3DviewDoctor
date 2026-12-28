"""Errors an agent may see: a code and fixed sentences, never an exception's own text.

``message`` tells the agent what to do next. ``text`` is for a person, in both languages, from the
section ``error`` of ``resources/phrases.json`` (a test keeps the codes of the two equal).
"""

from __future__ import annotations

from typing import Any

from .wording import own

MESSAGES: dict[str, str] = {
    "unknown_tool": "There is no tool with this name. 'details' lists the tools there are.",
    "invalid_arguments": "The arguments do not fit the input schema of this tool. See 'details'.",
    "arguments_too_large": "The arguments are larger than this tool accepts.",
    "budget_exhausted": "The call budget of this session is used up. Stop and tell the person.",
    "build_budget_exhausted": "The build budget of this session is used up. Stop and tell the person.",
    "not_permitted": "The operator has not enabled this tool for this workspace. Do not look for another way.",
    "approval_required": (
        "A person must approve this call first. Tell them the approval_id. They approve it outside "
        "this conversation. Then repeat exactly the same call."
    ),
    "unknown_id": "This id was not issued in this session. Use only ids that a tool returned to you.",
    "unknown_stack": "This study has no stack with this id. Use a stack_id from list_series.",
    "unknown_structure": "This report has no structure with this id. Use the ids from get_report.",
    "page_out_of_range": "There is no such page. 'pages' in the result of get_report gives the last one.",
    "task_does_not_fit": "This task is for another kind of scan: 'total' is for CT, 'total_mr' is for MR.",
    "no_model": "This report has no 3D model, so there is nothing to render.",
    "nothing_to_show": "Every structure would be hidden.",
    "not_in_model": (
        "These structures are not shown in the model, so a picture cannot be about them. Use "
        "structures with a state other than 'not_reliable', and do not hide them."
    ),
    "no_reviewed_look": (
        "This model holds a structure of accuracy tier C or D. The template has no reviewed look "
        "for it, so it makes no picture. render_view can make plain stills."
    ),
    "no_ai_version": (
        "No AI agent has handed in a version of this model that changed anything. Use 'measured'."
    ),
    "job_refused": (
        "The renderer's own check refused this order, so nothing was written. It was logged for "
        "the operator."
    ),
    "frame_budget_exhausted": (
        "This order has more pictures than the session has left. 'left' says how many it has."
    ),
    "step_refused": "This modelling step did not run or gave nothing. 'reason' and 'detail' say why.",
    "step_budget_exhausted": "The steps of this modelling workspace are used up. Hand in what there is.",
    "dry_run_budget_exhausted": "The dry runs of this modelling workspace are used up. Run the script as a step, or leave it.",
    "nothing_submitted": "No agent's version of this model was handed in, so there is nothing to audit.",
    "own_work": "This session made the version. Another session, with another agent, has to audit it.",
    "no_look": "This cannot be looked at. 'reason' says why.",
    "unknown_part": "The version that was handed in has no such part. Use the parts from audit_get.",
    "last_audit_round": "The rounds of correction are used up. Decide 'no_objection', 'care' or 'reject'.",
    "exchange_closed": "An answer was already given for this request. Start a new explain_request.",
    "study_unreadable": "The study could not be read as medical images. A person must look at it.",
    "segmentation_unavailable": "No segmentation model is available on this machine. A person must set it up.",
    "build_failed": "The pipeline stopped with an error, which was logged for the operator. No result exists.",
    "report_inconsistent": "The report contradicts itself, so nothing is stated from it. A person must look at it.",
    "integrity_error": "A stored file changed after it was written, so it is not used. A person must look at it.",
    "result_too_large": "The result is larger than this tool may return. Ask for less, if the tool allows it.",
    "result_blocked": "The result did not pass the output check, so it was withheld and logged.",
    "audit_unavailable": "The call could not be logged, so its result is withheld.",
    "internal_error": "The tool failed. The error was logged for the operator.",
}


class ToolError(Exception):
    """A refusal or failure that the agent is told about, by code."""

    def __init__(self, code: str, **details: Any):
        self.code = code
        self.details = details
        super().__init__(code)

    def payload(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "message": MESSAGES[self.code]}
        out["text"] = own("error", self.code)
        if self.details:
            out["details"] = self.details
        return out
