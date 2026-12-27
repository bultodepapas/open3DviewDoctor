"""Why a stack was chosen, rejected or limited, in approved wording.

The records of ingest and triage hold sentences. They are written by code, but they travel through
files, so they are not repeated here: the reason is derived again from the technical fields and
said with a sentence from ``resources/phrases.json``.
"""

from __future__ import annotations

from trasluz.core.gates import GateResult, Outcome
from trasluz.core.structures import Tier
from trasluz.explain.phrases import LANGUAGES
from trasluz.ingest import SeriesRecord, StackRecord, StudyRecord
from trasluz.triage.records import Candidate, TriageRecord
from trasluz.triage.rules import TIER_A_VOXEL_MM

from .wording import Coded, Text, coded, has_own, join, own


def _limit(language: str) -> str:
    text = str(TIER_A_VOXEL_MM)
    return text.replace(".", ",") if language == "es" else text


_LIMIT = {lang: _limit(lang) for lang in LANGUAGES}
#: Checks of ingest that are said with the wording of a reason.
_SAME = {"one_person": "several_people", "scale_unit_stated": "scale_not_confirmed"}


def reason(code: str) -> Coded:
    return Coded(code=code, text=own("reason", code, limit=_LIMIT))


def check_has_wording(check: str) -> bool:
    return check in _SAME or has_own("check", check)


def _of_check(check: str) -> Coded:
    if check in _SAME:
        return Coded(code=check, text=reason(_SAME[check]).text)
    return coded("check", check) if check_has_wording(check) else reason("other_check")


def _of_checks(gates: list[GateResult]) -> list[Coded]:
    # A dict keyed by code: the texts are dicts, so the items themselves have no hash.
    return list({c.code: c for c in (_of_check(g.check) for g in gates)}.values())


def why(series: SeriesRecord, stack: StackRecord, candidate: Candidate) -> list[Coded]:
    """The reasons behind the role and the best tier of one stack."""
    if candidate.role == "rejected":
        if series.localizer:
            return [reason("localizer")]
        if series.reformat:
            return [reason("reformat")]
        if series.source == "dicom" and series.modality not in ("CT", "MR"):
            return [reason("not_ct_or_mr")]
        return _of_checks([g for g in stack.gates if g.stops_pipeline]) or [reason("no_geometry")]
    if candidate.best_tier is Tier.A:
        return [reason("voxels_small_enough")]
    if not candidate.to_scale:
        return [reason("scale_not_confirmed")]
    caps = [g for g in stack.gates if g.outcome is not Outcome.PASS and g.values.get("caps_tier")]
    large = (stack.largest_voxel_side_mm or 0.0) > TIER_A_VOXEL_MM
    return ([reason("voxels_too_large")] if large else []) + _of_checks(caps)


def why_none(study: StudyRecord, choice: TriageRecord) -> list[Coded]:
    """Why no stack was chosen, and what is wrong with the stacks there are."""
    if choice.primary is not None:
        return []
    stopped = _of_checks([g for g in study.study_gates if g.stops_pipeline])
    if stopped:
        return stopped
    per_stack = [r for c in choice.candidates for r in why(*study.stack(c.stack_id), c)]
    return [reason("no_usable_series"), *{r.code: r for r in per_stack}.values()]


def stopped_by(gates: list[GateResult]) -> list[str]:
    """One code per gate that stopped the study."""
    return [f"gate_{n}" for n in sorted({g.gate for g in gates if g.stops_pipeline})]


def outcome_reason(code: str) -> Coded:
    """The sentence for a code that a finished run left behind."""
    if code.startswith("gate_"):
        number = code.removeprefix("gate_")
        why = own("gate_stop", number if has_own("gate_stop", number) else "other")
        return Coded(code=code, text=join(why, own("gate_stop", "consequence")))
    return reason(code) if has_own("reason", code) else reason("other_check")


#: Codes with a next step of their own, the most basic problem first.
_OWN_STEP = ("several_people", "gate_1", "gate_2", "no_task")


def next_step(status: str, reasons: list[Coded]) -> Text | None:
    """Who must look at what, after a stop or a refusal."""
    if status not in ("stopped", "refused"):
        return None
    aliases = {_SAME.get(r.code, r.code) for r in reasons}
    code = next((c for c in _OWN_STEP if c in aliases), status)
    return own("next_step", code)
