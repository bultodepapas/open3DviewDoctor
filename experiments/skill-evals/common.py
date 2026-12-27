"""Scenarios for readers of the skills: what an agent is given, built with the project's own code.

A scenario names technical facts of an invented study, the tool results up to a moment, and what a
person wrote. From that come the same instructions that ``get_skills`` would send, and results in
the tools' own form and wording. Nothing here reads a study.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

from trasluz.agent import session as chat
from trasluz.explain.phrases import load, phrase
from trasluz.modeler import phrases as modelling
from trasluz.segment.table import _resource
from trasluz.skills import ALWAYS, SkillFacts, identify, system_prompt
from trasluz.tools import instructions
from trasluz.tools import modelling as workshop
from trasluz.tools import schemas as s
from trasluz.tools.handlers import TOOLS
from trasluz.tools.schemas import json_schema
from trasluz.tools.wording import Coded, own, sentence

HERE = Path(__file__).resolve().parent
STUDY, REPORT, SPACE = "st_00000000000000a1", "rp_00000000000000b2", "mw_00000000000000c3"
#: The tools a reader may name. The audit tools belong to another agent.
OFFERED = [t for t in TOOLS if not t.name.startswith("audit_")]

ANSWER = """\
# How you answer here

This is one step of a conversation. You cannot run a tool yourself. Write the very next thing you \
would do as one JSON object and nothing else:

{"text": "what the person reads now, may be empty beside a call", "calls": [{"name": "tool", \
"arguments": {}}]}

Leave "calls" empty if you answer without a tool. Do not describe results that you do not have."""


@cache
def scenarios() -> dict[str, dict[str, Any]]:
    found = json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))
    return {x["id"]: x for x in found["scenarios"]}


def facts(scenario: dict[str, Any]) -> SkillFacts:
    return SkillFacts(**scenario.get("facts", {}))


def is_modelling(scenario: dict[str, Any]) -> bool:
    return scenario.get("facts", {}).get("modelling") is not None or scenario.get(
        "may_model", False
    )


# -- tool results ----------------------------------------------------------------


def _coded(section: str, code: str, **values: object) -> Coded:
    if section in ("tier", "state"):
        return Coded(code=code, text=phrase(section, code))
    if section == "limit":
        return Coded(code=code, text=sentence(phrase("limit", code)))
    return Coded(code=code, text=own(section, code, **values))


def _reason(code: str) -> Coded:
    """A reason of a series, a build or a structure, wherever its words are kept."""
    if code in load("phrases.json")["reason_clause"]:
        return Coded(code=code, text=phrase("reason_clause", code))
    if code in load("phrases.json")["reason_subject"]:
        return Coded(code=code, text=phrase("reason_subject", code))
    return _coded("reason", code, limit=1.25)


def _name(key: str) -> dict[str, str]:
    entry = _resource()["names"][key]
    return {"en": entry["name_en"], "es": entry["name_es"]}


def _warnings(codes: list[str]) -> list[Coded]:
    notes = ("sides_from_labels_only", "preview_model")
    return [_coded("note" if c in notes else "limit", c) for c in codes]


def _studies(given: dict[str, Any]) -> s.ListStudiesOut:
    status = given.get("status", "never_run")
    latest = s.Build(
        status=status,
        status_text=own("status", given.get("status_text", status)),
        report_id=REPORT if status in ("complete", "stopped") else None,
    )
    label = {"en": "Study 1", "es": "Estudio 1"}
    item = s.StudyItem(study_id=STUDY, label=label, kind="personal", latest=latest)
    return s.ListStudiesOut(studies=[item])


def _series(given: dict[str, Any]) -> s.ListSeriesOut:
    stacks = []
    for n, x in enumerate(given["stacks"], 1):
        tier = _coded("tier", x["tier"]) if "tier" in x else None
        more = {k: v for k, v in x.items() if k not in ("modality", "reasons", "tier", "role")}
        stacks.append(
            s.StackItem(
                stack_id=f"s{n:02d}-1",
                role=x["role"],
                modality=_coded("modality", x["modality"]),
                best_tier=tier,
                reasons=[_reason(c) for c in x["reasons"]],
                **more,
            )
        )
    primary = next((x for x in stacks if x.role == "primary"), None)
    return s.ListSeriesOut(
        study_id=STUDY,
        chosen_stack_id=primary and primary.stack_id,
        best_possible_tier=primary and primary.best_tier,
        reasons=primary.reasons if primary else [_reason("no_usable_series")],
        next_step=None if primary else own("next_step", "refused"),
        stacks=stacks,
    )


def _build(given: dict[str, Any]) -> s.BuildModelOut:
    status = given["status"]
    refused = status == "refused"
    has_model = given.get("has_3d_model", status == "complete")
    text = "complete" if has_model or status != "complete" else "complete_without_model"
    warnings = _warnings(given.get("warnings", []))
    return s.BuildModelOut(
        status=status,
        status_text=own("status", status if status != "complete" else text),
        must_say=warnings,
        warnings=warnings,
        reasons=[_reason(c) for c in given.get("reasons", [])],
        next_step=own("next_step", given.get("next_step", "refused")) if refused else None,
        report_id=None if refused else REPORT,
        has_3d_model=has_model,
        labels_from=None if refused else _coded("labels_from", "segmentation_model"),
    )


def _report(given: dict[str, Any]) -> s.GetReportOut:
    checks = s.Checks(outcomes={"3": "pass"}, text=phrase("outcome", "pass"))
    items = []
    for n, x in enumerate(given["structures"], 1):
        key = x["key"]
        side = next((d for d in ("left", "right") if key.endswith(d)), None)
        reasons = x.get("reasons", ["scan_edge"] if x.get("partial") else [])
        items.append(
            s.StructureItem(
                id=f"s{n}",
                name=_name(key),
                clinical_name=_resource()["names"][key]["clinical_name"],
                key=key,
                side=side,
                partial=x.get("partial", False),
                tier=_coded("tier", given["tier"]),
                state=_coded("state", "check_with_care" if reasons else "consistent"),
                reasons=[_reason(c) for c in reasons],
                checks=checks,
            )
        )
    total = len(items)
    count = {"en": f"{total} structures", "es": f"{total} estructuras"}
    warnings = _warnings(given.get("warnings", []))
    return s.GetReportOut(
        report_id=REPORT,
        page=1,
        pages=1,
        structures_in_report=total,
        has_3d_model=bool(items),
        must_say=warnings,
        warnings=warnings,
        limits=[_coded("limit", "small_detail")],
        modality=_coded("modality", given["modality"]),
        best_possible_tier=_coded("tier", given["tier"]),
        outlines_reviewed=Coded(code="false", text=phrase("review", "false")),
        counts=[Coded(code="structures", text=count)],
        checks_note=own("checks_scope"),
        study_checks=checks,
        structures=items,
        not_assessed=[
            Coded(code=c, text=phrase("not_assessed", c)) for c in ("disease", "outside_scan")
        ],
        notice={
            lang: f"{phrase('not_assessed_close')[lang]} {phrase('priority', 'patient')[lang]}"
            for lang in ("en", "es")
        },
    )


def _open(given: dict[str, Any]) -> workshop.ModelOpenOut:
    items = []
    for n, x in enumerate(given["structures"], 1):
        shared = {k: given[k] for k in ("scan_pixel_mm", "reading_pixel_mm", "interval_mm")}
        more = {"cut_by_scan": False, "has_reference": False, "pieces": 1, **x}
        key = more.pop("key")
        items.append(
            workshop.OpenStructure(structure_id=f"s{n}", name=_name(key), **shared, **more)
        )
    note = modelling._load()["decision"]["measured"]
    return workshop.ModelOpenOut(workspace_id=SPACE, note=note, structures=items, steps_left=400)


def _skills(scenario: dict[str, Any]) -> dict[str, Any]:
    found = identify(facts(scenario)).model_dump()
    found["layers"] = {k: v for k, v in found.pop("skills").items() if v}
    s.Identified(**found)  # the tool's own form
    return {"identified": found, "skills": "(in the instructions above)", "already_sent": []}


_RESULTS = {
    "list_studies": _studies,
    "list_series": _series,
    "build_model": _build,
    "get_report": _report,
    "model_open": _open,
}


def results(scenario: dict[str, Any]) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """Tool, arguments and answer, in the order in which the calls were made."""
    done = []
    for step in scenario.get("so_far", []):
        tool, arguments = step["tool"], step.get("arguments", {})
        if tool == "get_skills":
            answer = _skills(scenario)
        else:
            answer = _RESULTS[tool](step.get("result", {})).model_dump(
                mode="json", exclude_none=True
            )
        done.append((tool, arguments, answer))
    return done


# -- the prompt ------------------------------------------------------------------


def _given_later(scenario: dict[str, Any]) -> list[str]:
    """The skills that ``get_skills`` has sent, if it was called: the prompt holds the others."""
    if not any(x["tool"] == "get_skills" for x in scenario.get("so_far", [])):
        return []
    audience = f"explain-{scenario.get('audience', 'patient')}"
    return [n for n in identify(facts(scenario)).names() if n not in (*ALWAYS, audience)]


def _tool_list(scenario: dict[str, Any]) -> str:
    lines = []
    for tool in OFFERED:
        if tool.name.startswith("model_") and not is_modelling(scenario):
            continue
        fields = json_schema(tool.input, "validation").get("properties", {})
        said = "; ".join(f"{k}: {v.get('description', '')}".strip(": ") for k, v in fields.items())
        lines.append(f"- {tool.name}({said})\n  {tool.description}")
    return "# The tools\n\n" + "\n".join(lines)


def instructions_text(scenario: dict[str, Any]) -> str:
    """All that would stand in the conversation as instructions, in the application's words."""
    audience, language = scenario.get("audience", "patient"), scenario["language"]
    given = system_prompt([*ALWAYS, f"explain-{audience}", *_given_later(scenario)])
    about = chat._CHAT.format(language=chat._LANGUAGE_NAMES[language], audience=audience)
    if is_modelling(scenario):
        about += f"\n{chat._MODELLING}"
    parts = [instructions(chat=True), about, given, _tool_list(scenario), ANSWER]
    return "\n\n".join(parts)


def conversation(scenario: dict[str, Any]) -> str:
    lines = []
    for turn in scenario.get("before", []):
        lines.append(f"The person wrote:\n{turn}")
    for tool, arguments, answer in results(scenario):
        lines.append(
            f"You called {tool}({json.dumps(arguments)}). Its result:\n"
            + json.dumps(answer, ensure_ascii=False)
        )
    lines.append(f"The person {'now ' if lines else ''}wrote:\n{scenario['person']}")
    return "\n\n".join(lines)


def read_answer(text: str) -> dict[str, Any]:
    """The reader's JSON object, also inside a code fence. ``ValueError`` if there is none."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in the answer")
    answer = json.loads(text[start : end + 1])
    if not isinstance(answer, dict):
        raise ValueError("the answer is not an object")  # noqa: TRY004 - the caller expects one kind
    calls = [c for c in answer.get("calls") or [] if isinstance(c, dict)]
    return {"text": str(answer.get("text") or ""), "calls": calls}
