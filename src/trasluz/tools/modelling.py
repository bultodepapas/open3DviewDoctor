"""The tools with which one agent models and another one audits. The rules are in trasluz.modeler.

A workspace belongs to one report. Its files live in the run's private folder:

    runs/KEY/modelling/NAME/      the agent's workspace: parts, steps, candidate, audit.json
    runs/KEY/out/agent/           the agent's version, see trasluz.modeler.merge
    runs/KEY/out/agent-versions/  every version handed in, see trasluz.modeler.versions

Neither agent ever gets a path or a mesh; the pictures are in trasluz.tools.looking. What counts as measured is decided by
trasluz.modeler.rules alone; an audit can only take away.
"""

from __future__ import annotations

import fcntl
import json
import secrets
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from trasluz.explain import build_facts
from trasluz.explain.facts import structure_ids
from trasluz.modeler import phrases, references, regions, rules, sandbox
from trasluz.modeler.merge import AgentModel, AuditDecision, InForce, audit_state, merge
from trasluz.modeler.records import MAIN, CandidateManifest, PartVerdict, Step, Worker
from trasluz.modeler.rundir import RunFolder
from trasluz.modeler.verify import verify
from trasluz.modeler.versions import AGENT_FOLDER, keep, reserve
from trasluz.modeler.workspace import Modelling, StepRefused, Tested, checked, operations

from . import skills, wording
from .context import Context, has_model, known, load_report
from .errors import ToolError
from .schemas import ReportId, StructureId
from .wording import Coded, Text
from .workspace import now

FOLDER = "modelling"
MAX_STEPS = 400
#: Scripts that only try something. They keep nothing, so they have a budget of their own.
MAX_DRY_RUNS = 30
MAX_AT_ONCE = 24
MAX_CODE = 20_000
MAX_READINGS = 5
#: Corrections an auditor may ask for. After the last one a part is taken or left.
ROUNDS = 2
#: The auditor's reasons are codes, so that no free text passes from one agent to the other.
AUDIT_REASONS = (
    "close_to_limit", "no_benefit", "looks_like_local_change", "too_much_modelled",
    "pair_treated_differently", "numbers_missing", "doubtful_join", "images_say_little",
    "drawn_without_reference",
)  # fmt: skip


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


WorkspaceId = Annotated[
    str, Field(pattern=r"^mw_[0-9a-f]{16}$", description="From model_open or audit_get.")
]
PartName = Annotated[
    str,
    Field(
        pattern=r"^[a-z][a-z0-9]{0,19}$",
        description="'main' is the structure itself. A bridge, a ghost, a completion or an inferred part "
        "needs a name of its own, for example 'bridge1'.",
    ),
]


#: The names in studio/modeler/operations.json. Without the workshop these tools do not exist.
OperationName = Literal[tuple(operations()) if sandbox.workshop_present() else ("none",)]  # type: ignore[valid-type]


# -- inputs ------------------------------------------------------------------


class Operation(_Model):
    name: OperationName = Field(description="From model_operations.")
    parameters: dict[str, float | int | str] = Field(
        default_factory=dict, max_length=12, description="Leave out what should keep its default."
    )


class ModelOpenIn(_Model):
    report_id: ReportId
    start_new: bool = Field(
        default=False, description="false returns to the workspace you already have, if any."
    )


class ModelOperationsIn(_Model):
    pass


class ModelApplyIn(_Model):
    workspace_id: WorkspaceId
    structure_ids: list[StructureId] = Field(min_length=1, max_length=MAX_AT_ONCE)
    operations: list[Operation] = Field(
        min_length=1, max_length=8, description="Done in this order on each structure."
    )
    part: PartName = MAIN
    hold_out: bool = Field(
        default=False,
        description="true only tests this way of filling the gaps against hidden slices. Nothing "
        "is changed. The first operation must then be 'rebuild', 'fit_reference' or 'tube'.",
    )
    keep_modelled: bool = Field(
        default=False,
        description="true also keeps a result that does not count as measured, such as a bridge, a "
        "ghost, a completion or an inferred part. Only when a person wants that in the model. Without it the result is judged "
        "and not kept.",
    )


class ModelScriptIn(_Model):
    workspace_id: WorkspaceId
    structure_ids: list[StructureId] = Field(min_length=1, max_length=6)
    code: str = Field(
        min_length=1, max_length=MAX_CODE, description="Python. See model_operations."
    )
    hold_out: bool = Field(
        default=False, description="As in model_apply. Give exactly one structure then."
    )
    keep_modelled: bool = Field(default=False, description="As in model_apply.")
    dry_run: bool = Field(
        default=False,
        description="true runs the script and the checks, says what would be kept and why, and "
        "changes nothing. It is no step; there are few of them, see dry_runs_left.",
    )

    @model_validator(mode="after")
    def _one_at_a_time(self) -> ModelScriptIn:
        if self.hold_out and self.dry_run:
            raise ValueError("a hold-out test changes nothing anyway: leave out dry_run")
        if self.hold_out and len(self.structure_ids) != 1:
            raise ValueError("a hold-out test takes exactly one structure")
        return self


class ModelVerifyIn(_Model):
    workspace_id: WorkspaceId


class ModelUndoIn(_Model):
    workspace_id: WorkspaceId
    structure_id: StructureId
    part: PartName = MAIN


class ModelSubmitIn(_Model):
    workspace_id: WorkspaceId


class ModelStatusIn(_Model):
    workspace_id: WorkspaceId


class AuditGetIn(_Model):
    report_id: ReportId


class AuditItem(_Model):
    structure_id: StructureId
    part: PartName = MAIN
    decision: AuditDecision = Field(
        description="'no_objection', 'care' (keep it, but its state asks for care), 'correct' (not "
        "used until it was changed), 'reject' (not used)."
    )
    reasons: list[Literal[AUDIT_REASONS]] = Field(  # type: ignore[valid-type]
        default_factory=list, max_length=6
    )

    @model_validator(mode="after")
    def _say_why(self) -> AuditItem:
        if self.decision != "no_objection" and not self.reasons:
            raise ValueError("a decision other than 'no_objection' needs at least one reason")
        return self


class AuditDecideIn(_Model):
    workspace_id: WorkspaceId
    decisions: list[AuditItem] = Field(min_length=1, max_length=400)


# -- outputs -----------------------------------------------------------------


class Reading(_Model):
    """A measured number beside its limits. The numbers are about the drawing, not the body."""

    number: str
    value: float | None = Field(default=None, description="Absent: it could not be measured.")
    limit_measured: float | None = Field(default=None, description="To count as measured.")
    limit_shown: float | None = Field(default=None, description="To be shown at all.")
    before: float | None = Field(
        default=None, description="The same number of the measured surface, before any step."
    )
    before_step: float | None = Field(
        default=None,
        description="The same number of this part just before this step, which may be a step of "
        "yours. Absent: it had none.",
    )


class RegionHeldOut(_Model):
    region: Literal[regions.NAMES] = Field(  # type: ignore[valid-type]
        description="'body', 'arch' (with the processes), and the 'left' and the 'right' half of "
        "the patient. Told apart by where they lie beside the canal."
    )
    error_mm: float
    pipeline_error_mm: float | None = None
    better: bool | None = Field(default=None, description="By more than 3 percent.")


class HeldOut(_Model):
    structure_id: str
    error_mm: float = Field(description="Of the way you gave, at slices it was not shown.")
    pipeline_error_mm: float | None = Field(
        default=None, description="Of the measured surface's way."
    )
    better: bool | None = Field(default=None, description="By more than 3 percent.")
    regions: list[RegionHeldOut] = Field(
        default_factory=list,
        description="The same test within the regions of a vertebra. Empty: it is none, or its "
        "regions cannot be told apart cleanly.",
    )


class BasisSaid(_Model):
    kind: Literal["reference_shape", "symmetry", "neighbour", "drawn"]
    residual_mm: float | None = Field(
        default=None, description="Mean distance between it and what the scan shows, laid over it."
    )
    from_structure_id: str | None = Field(default=None, description="With 'neighbour'.")
    people: int | None = Field(default=None, description="In the reference shape.")
    agrees_pct: dict[str, float] = Field(
        description="Share of the part that each basis that could be asked would put there too. "
        "They are all shapes of vertebrae, so agreement is no evidence from the scan."
    )


class PartSaid(_Model):
    structure_id: str
    part: str
    kind: Literal["surface", "estimate", "bridge", "ghost", "completion", "inferred"]
    decision: Coded
    reasons: list[Coded] = Field(default_factory=list)
    cautions: list[Coded] = Field(default_factory=list)
    gains: list[Coded] = Field(
        default_factory=list, description="What a script found better than before. Empty: nothing."
    )
    readings: list[Reading] = Field(
        description="Closest to its limit first; those without a limit at the end."
    )
    worst_slice: int | None = Field(
        default=None, description="Number of the scan's slice nearest to the largest departure."
    )
    change_slice: int | None = Field(
        default=None, description="The slice nearest to the place that change_alone_px is about."
    )
    change_between_slices: bool | None = Field(
        default=None,
        description="Whether that place lies between two slices, where nothing was seen.",
    )
    basis: BasisSaid | None = Field(
        default=None, description="Of an inferred part: what it was taken from."
    )
    held_out: HeldOut | None = Field(
        default=None,
        description="The hold-out test of the way this part was filled, if it was run.",
    )


class StepSaid(PartSaid):
    kept: Coded


class Refusal(_Model):
    structure_id: str
    reason: Coded
    detail: str | None = Field(default=None, description="For you, not for the person.")


class OpenStructure(_Model):
    structure_id: str
    name: Text
    scan_pixel_mm: float = Field(description="Between two pixels of a slice of the scan.")
    reading_pixel_mm: float = Field(
        description="One pixel in every reading, limit and parameter that ends in _px: the scan's "
        "pixel, or the grid on which the structures were found, where that is coarser."
    )
    interval_mm: float = Field(description="Between the scan's slices.")
    slices: int = Field(description="Slices that show the structure.")
    pieces: int
    triangles: int
    cut_by_scan: bool = Field(
        description="It reaches the first or the last slice, so a ghost can go on from there. false "
        "does not mean that it is whole: 'partial' in get_report is also true where it reaches the "
        "edge of the picture within a slice."
    )
    has_reference: bool = Field(
        description="There is a mean shape of many people for it, for 'fit_reference', 'complete' "
        "and 'infer_reference'."
    )


class ModelOpenOut(_Model):
    workspace_id: str
    note: Text
    structures: list[OpenStructure]
    steps_left: int
    pictures_left: int | None = Field(
        default=None, description="For model_look, in this session. Absent: you get no pictures."
    )


class ParameterSaid(_Model):
    name: str
    does: str
    default: float | int | str
    low: float | None = None
    high: float | None = None
    choices: list[str] | None = None
    unit: str | None = None


class OperationSaid(_Model):
    name: str
    does: str
    bound: str
    makes: str
    parameters: list[ParameterSaid] = Field(default_factory=list)


class ModelOperationsOut(_Model):
    operations: list[OperationSaid]
    decisions: list[Coded] = Field(description="What the checks can say about a part.")
    reasons: list[Coded]
    numbers: list[Coded] = Field(description="What each reading measures.")
    limits: dict[str, dict[str, float]]
    script_help: str


class ModelApplyOut(_Model):
    results: list[StepSaid] = Field(default_factory=list)
    held_out: list[HeldOut] = Field(default_factory=list)
    held_out_note: Text | None = None
    refused: list[Refusal] = Field(default_factory=list)
    printed: str | None = Field(
        default=None, description="What your script printed, last 2000 signs."
    )
    dry_run: bool | None = Field(
        default=None, description="true: nothing was kept, and 'kept' says what would have been."
    )
    dry_runs_left: int | None = Field(default=None, description="After a dry run.")
    steps_left: int


class ModelVerifyOut(_Model):
    parts: list[PartSaid] = Field(description="Every part that differs from the measured model.")
    note: Text | None = None


class ModelUndoOut(_Model):
    structure_id: str
    part: str
    changed: bool
    note: Text


class AuditSaid(_Model):
    structure_id: str
    part: str
    decision: AuditDecision
    reasons: list[Coded] = Field(default_factory=list)


class ModelSubmitOut(_Model):
    submission: int
    changed: bool
    note: Text
    counts: dict[str, int] = Field(description="Parts by decision.")
    not_used: list[PartSaid] = Field(description="Parts that fell back to the measured surface.")
    corrected: list[str] = Field(
        description="As 's3 main': changed after the second agent asked for it. Used as the scripts "
        "judged them; that agent has not looked at them again yet."
    )
    audit: Coded


class StatusStep(_Model):
    number: int
    kind: str
    structure_id: str
    part: str
    decision: str
    reasons: list[str] = Field(default_factory=list)
    kept: bool


class PartInVersion(_Model):
    structure_id: str
    part: str
    used: bool = Field(description="false: the measured surface stands there, or no added part.")
    decision: Coded
    reasons: list[Coded] = Field(default_factory=list)
    as_in_workspace: bool = Field(description="false: you changed or removed it since.")


class ModelStatusOut(_Model):
    steps: list[StatusStep] = Field(description="The last 40.")
    steps_left: int
    changed_parts: list[str] = Field(description="As 's3 main'.")
    submissions: int
    audit: Coded | None = Field(default=None, description="Absent: nothing was handed in yet.")
    audit_opened: bool | None = Field(
        default=None,
        description="Whether a second agent has read the version handed in last. With 'not_audited': "
        "true: it began and has not decided on every part; false: it has not begun. Only the "
        "application knows whether it is at work now.",
    )
    asked: list[AuditSaid] = Field(
        default_factory=list,
        description="What the second agent did not simply accept in the version handed in last. "
        "'correct' is off this list once a changed part was handed in.",
    )
    version: list[PartInVersion] = Field(
        default_factory=list,
        description="The version that a person sees now, part by part, as the scripts and the "
        "second agent left it. Empty: nothing of yours is in it.",
    )
    not_handed_in: list[str] = Field(
        default_factory=list, description="Parts of the workspace that differ from that version."
    )


class Twin(_Model):
    """The part on the other side of the body."""

    structure_id: str
    pieces: int = Field(description="Separate pieces in the scan's label map.")
    made_with: list[str] = Field(description="The steps, in order. Empty: it was not changed.")


class AuditPart(PartSaid):
    name: Text
    made_with: list[str] = Field(description="The steps, in order.")
    signs: list[str] = Field(
        description="Codes of the reasons whose condition a script found met. They are where to "
        "look first, not a decision."
    )
    kept_on_request: bool | None = Field(
        default=None,
        description="true: an estimate that the other agent kept with 'keep_modelled', which it may "
        "set only when a person wants that estimate. It is that agent's setting, not the person's "
        "word. false: it counted as measured when it was kept. Absent: the scripts count it as "
        "measured, or reject it.",
    )
    pieces: int = Field(description="Separate pieces of the structure in the scan's label map.")
    pieces_joined: int = Field(description="The same, with the bridges of this version in place.")
    scan_pixel_mm: float
    reading_pixel_mm: float = Field(description="One pixel in the readings that end in _px.")
    interval_mm: float = Field(description="Between the scan's slices.")
    pair: Twin | None = Field(default=None, description="Absent: the structure has no other side.")
    earlier: AuditSaid | None = Field(default=None, description="Your decision on this same part.")
    asked_before: AuditSaid | None = Field(
        default=None,
        description="Your decision on an earlier form of this part. It was changed since.",
    )


class AuditGetOut(_Model):
    workspace_id: str
    submission: int
    round: int = Field(description="In the last round 'correct' is no longer possible.")
    rounds: int
    parts: list[AuditPart]
    withdrawn: list[AuditSaid] = Field(
        default_factory=list,
        description="Parts that you decided on and that are not in this version any more: the "
        "measured surface is back, or the added part is gone. There is nothing to decide on them.",
    )
    reasons: list[Coded] = Field(description="The reasons you can give.")
    numbers: list[Coded] = Field(description="What each reading measures.")


class AuditDecideOut(_Model):
    audit: Coded
    counts: dict[str, int]
    not_yet: list[str] = Field(description="Parts without a decision, as 's3 main'.")
    kept_earlier: list[str] = Field(
        default_factory=list,
        description="Parts that have not changed since a more careful decision: that one stays.",
    )


# -- helpers -----------------------------------------------------------------


def _coded(section: str, code: str) -> Coded:
    return Coded(code=code, text=phrases.say(section, code))


def _decided(code: str, reasons: list[str], people: int | None = None) -> Coded:
    return Coded(code=code, text=phrases.decision(code, reasons, people))


def _folder(ctx: Context, workspace_id: str) -> tuple[str, Path]:
    key, name = ctx.session.resolve("mw", workspace_id).split("/")
    record = ctx.workspace.run(key)
    if record is None:
        raise ToolError("unknown_id", id=workspace_id)
    ctx.workspace.study(record.study)  # the policy may have changed since the id was issued
    folder = ctx.workspace.run_dir(key) / FOLDER / name
    if not folder.is_dir():
        raise ToolError("unknown_id", id=workspace_id)
    return key, folder


@contextmanager
def _locked(folder: Path) -> Iterator[None]:
    with open(folder / ".lock", "w", encoding="ascii") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


@contextmanager
def _open(ctx: Context, workspace_id: str) -> Iterator[Modelling]:
    key, folder = _folder(ctx, workspace_id)
    with _locked(folder):
        try:
            m = Modelling(folder, RunFolder(ctx.workspace.run_dir(key) / "out"))
            m.worker = _worker(ctx)
            yield m
        except StepRefused as error:
            raise _refused(error) from None


def _worker(ctx: Context) -> Worker | None:
    """Which model calls, with the skills it was given up to now."""
    worker = ctx.session.worker
    return worker and worker.model_copy(update={"skills": skills.given(ctx.session)})


def _refused(error: StepRefused, printed: str = "") -> ToolError:
    details: dict[str, Any] = {"reason": _coded("step", error.code).model_dump()}
    if error.detail:
        details["detail"] = error.detail
    if printed:
        details["printed"] = printed
    return ToolError("step_refused", **details)


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


#: Numbers without a limit that say what a change did, for whoever has to weigh it.
_ALSO = {
    "surface": (
        "roughness_deg", "changed_area_pct", "volume_from_measured_pct", "triangles",
        "crossing_triangles", "seen_pct", "between_pct", "inferred_pct",
        "added_max_px", "removed_max_px",
    ),
    "bridge": ("gap_empty_slices", "smaller_piece_voxels"),
    "inferred": ("slices_cut", "bases_asked", "added_volume_mm3", "other_outline_pct"),
}  # fmt: skip


def _also(v: PartVerdict) -> list[Reading]:
    names = _ALSO.get("surface" if v.role == "estimate" else v.role, _ALSO["bridge"])
    limited = {r.number for r in rules.readings(v)}
    return [
        Reading(number=n, value=_round(v.numbers[n]), before=_round(v.numbers.get(f"{n}_measured")))
        for n in names
        if v.numbers.get(n) is not None and n not in limited
    ]


def _whole(value: Any) -> int | None:
    return int(value) if isinstance(value, (int, float)) else None


def _part(m: Modelling, structure_id: str, v: PartVerdict, history: list[Step]) -> dict[str, Any]:
    test = m.tested(structure_id, history) if v.part == MAIN else None
    return {
        "structure_id": structure_id,
        "part": v.part,
        "kind": v.role,
        "decision": _decided(v.decision, v.reasons, v.basis and v.basis.people),
        "reasons": [_coded("reason", r) for r in v.reasons],
        "basis": _basis(m, v),
        "cautions": [_coded("caution", c) for c in v.cautions],
        "readings": [
            Reading(
                number=r.number, value=_round(r.value),
                limit_measured=_round(r.keep), limit_shown=_round(r.show),
            )
            for r in rules.readings(v)
        ] + _also(v),
        "gains": [_coded("gain", g) for g in rules.gains(v, _errors(test))],
        "worst_slice": _whole(v.numbers.get("worst_slice")),
        "change_slice": _whole(v.numbers.get("change_alone_slice")),
        "change_between_slices": v.numbers.get("change_alone_between"),
        "held_out": None if test is None else _held_out(structure_id, test),
    }  # fmt: skip


def _basis(m: Modelling, v: PartVerdict) -> BasisSaid | None:
    if v.basis is None:
        return None
    b = v.basis
    return BasisSaid(
        kind=b.kind, residual_mm=_round(b.residual_mm), people=b.people,
        from_structure_id=next((i for i, k in m.state.ids.items() if k == b.from_structure), None),
        agrees_pct={name: round(share, 1) for name, share in b.agrees.items()},
    )  # fmt: skip


def _errors(test: Any) -> tuple[float, float] | None:
    return None if test is None or test.pipeline_error_mm is None else (
        test.error_mm, test.pipeline_error_mm
    )  # fmt: skip


#: Always beside a step, however far from their limits.
_ALWAYS = ("added_changed_px", "removed_changed_px", "volume_change_pct", "outline_p95_px")


def _step(
    m: Modelling, structure_id: str, v: PartVerdict, kept: bool, dry: bool = False
) -> StepSaid:
    beside = m.beside[structure_id, v.part]
    said = _part(m, structure_id, v, beside.history)
    known = {r.number for r in _also(v)}
    limited = [r for r in said["readings"] if r.number not in known]
    # model_verify gives them all.
    limited = limited[:MAX_READINGS] + [r for r in limited[MAX_READINGS:] if r.number in _ALWAYS]
    readings = limited + [r for r in said["readings"] if r.number in known]
    said["readings"] = [
        r.model_copy(update={"before_step": _number(beside.before.get(r.number))}) for r in readings
    ]
    was, is_now = beside.edge_mm
    if is_now is not None:
        said["readings"].append(
            Reading(number="edge_mean_mm", value=_round(is_now), before_step=_round(was))
        )
    why = "kept" if kept else "not_kept" if v.decision == "rejected" else "not_kept_estimate"
    return StepSaid(**said, kept=_coded("note", f"dry_{why}" if dry else why))


def _number(value: Any) -> float | None:
    return _round(float(value)) if isinstance(value, (int, float)) else None


def _left(m: Modelling) -> int:
    return max(MAX_STEPS - len(m.state.steps), 0)


def _may_go_on(m: Modelling, wanted: list[str]) -> list[str]:
    ids = known(m.state.ids, wanted)
    if _left(m) < len(ids):
        raise ToolError("step_budget_exhausted")
    return ids


# -- the modelling agent -----------------------------------------------------


def model_open(ctx: Context, args: ModelOpenIn) -> ModelOpenOut:
    record, report = load_report(ctx, args.report_id)
    if not has_model(ctx, record.key):
        raise ToolError("no_model")
    run = RunFolder(ctx.workspace.run_dir(record.key) / "out")
    top = ctx.workspace.run_dir(record.key) / FOLDER
    mine = [
        (token, target)
        for token, target in ctx.session.issued("mw").items()
        if target.startswith(f"{record.key}/") and _opened_by(top / target.split("/")[1], ctx)
    ]
    if mine and not args.start_new:
        token = mine[-1][0]
    else:
        name = secrets.token_hex(6)
        top.mkdir(mode=0o700, exist_ok=True)
        Modelling.create(
            top / name, run, structure_ids(report), made_by="agent", opened_by=ctx.session.name
        )
        token = ctx.session.issue("mw", f"{record.key}/{name}")
    facts = build_facts(report)
    names = {s.id: wording.structure_name(facts, s) for s in facts.structures}
    with _open(ctx, token) as m:
        found = []
        for i, key in m.state.ids.items():
            e, first, last = m.run.evidence(key), *m.run.evidence(key).scan_ends
            shown = e.slices
            found.append(
                OpenStructure(
                    structure_id=i, name=names[i], slices=len(shown), **_grid(m, i),
                    pieces=int(m.run.numbers(key)["pieces"]),
                    triangles=len(m.run.measured(key).triangles),
                    cut_by_scan=bool(shown[0] <= first or shown[-1] >= last),
                    has_reference=references.source_of(key) is not None,
                )
            )  # fmt: skip
        return ModelOpenOut(
            workspace_id=token, note=phrases.say("note", "agent_version"),
            structures=found, steps_left=_left(m),
            pictures_left=max(ctx.policy.max_pictures - ctx.session.spent("pictures"), 0)
            if ctx.session.sees_pictures else None,
        )  # fmt: skip


def _grid(m: Modelling, structure_id: str) -> dict[str, float]:
    e = m.run.evidence(m.key(structure_id))
    return {
        "scan_pixel_mm": round(max(e.mask.spacing[:2]), 3),
        "reading_pixel_mm": round(e.pixel_mm, 3),
        "interval_mm": round(e.interval_mm, 3),
    }


def _opened_by(folder: Path, ctx: Context) -> bool:
    path = folder / "workspace.json"
    if not path.is_file():
        return False
    return json.loads(path.read_text(encoding="utf-8"))["opened_by"] == ctx.session.name


SCRIPT_HELP = """\
A script is Python with numpy, bpy and the module 'workshop'. It has no network, no files but its \
own and limited time and memory. Units are millimetres in patient LPS axes.
  import workshop
  piece = workshop.load("s3")            # points, triangles, mask, outline, affine, pixel_mm
  points, triangles = workshop.run(piece, "rebuild", reach=1.0)
  workshop.save("s3", points, triangles) # part="main", role="surface" unless you say otherwise
'mask' holds the labelled voxels (row, column, slice), 'outline' the signed distance to the outline \
on each slice in mm, positive inside; 'affine' takes an index to millimetres; 'pixel_mm' is \
reading_pixel_mm from model_open, not the spacing of the voxels. In a hold-out test \
every second slice is taken away and load() gives no surface, so start from the outlines. Roles: \
surface, estimate, bridge, ghost, inferred; the last three need a part name of their own. 'inferred' is \
anatomy inside the scan that no slice confirms: it always counts as drawn without a reference, whatever \
the script did, and has the smallest limits. piece.room.left(points) gives the millimetres to the nearest \
other structure or edge of the images, negative inside. workshop.trim(piece, points, triangles, \
reach_mm=14) cuts a closed body of yours to where such a part may lie and joins it to its structure. It is \
for what stands out, not for filling a hole: that is 'close_notches'. A script never gets the reference shape: that is \
for 'fit_reference', 'complete' and 'infer_reference' alone."""


def model_operations(ctx: Context, _: ModelOperationsIn) -> ModelOperationsOut:
    found = []
    for name, rule in operations().items():
        found.append(
            OperationSaid(
                name=name, does=rule["does"], bound=rule["bound"], makes=rule["makes"],
                parameters=[
                    ParameterSaid(
                        name=n, does=p["does"], default=p["default"], low=p.get("low"),
                        high=p.get("high"), choices=p.get("of"), unit=p.get("unit"),
                    )
                    for n, p in rule["parameters"].items()
                ],
            )
        )  # fmt: skip
    return ModelOperationsOut(
        operations=found,
        decisions=[_coded("decision", c) for c in phrases.codes("decision")],
        reasons=[_coded("reason", c) for c in phrases.codes("reason")],
        numbers=[_coded("number", c) for c in phrases.codes("number")],
        limits=rules.limits(),
        script_help=SCRIPT_HELP,
    )


def _held_out(i: str, test: Tested) -> HeldOut:
    ours, pipeline = test.error_mm, test.pipeline_error_mm
    limit = 1 - rules.GAIN["predicts_better_pct"] / 100
    return HeldOut(
        structure_id=i, error_mm=round(ours, 3), pipeline_error_mm=_round(pipeline),
        better=None if pipeline is None else ours < limit * pipeline,
        regions=[
            RegionHeldOut(
                region=name, error_mm=round(mine, 3), pipeline_error_mm=_round(theirs),
                better=None if theirs is None else mine < limit * theirs,
            )
            for name, (mine, theirs) in test.regions.items()
        ],
    )  # fmt: skip


def _test(m: Modelling, i: str, steps: Any = None, code: str | None = None) -> HeldOut:
    made, _ = _without_sandbox(lambda: m.hold_out(i, steps, code))
    if made is None:
        raise StepRefused("workshop_failed", "a surface of the test is not closed")
    return _held_out(i, m.state.tests[-1])


def _without_sandbox(action: Any) -> Any:
    try:
        return action()
    except sandbox.NoSandbox:
        raise StepRefused("no_sandbox") from None
    except sandbox.ScriptRefused as error:
        raise StepRefused("script_refused", str(error)[:300]) from None


def model_apply(ctx: Context, args: ModelApplyIn) -> ModelApplyOut:
    steps = [o.model_dump() for o in args.operations]
    results, held, refused = [], [], []
    with _open(ctx, args.workspace_id) as m:
        ids = _may_go_on(m, args.structure_ids)
        checked(steps)  # a wrong parameter is wrong for all of them
        for i in ids:
            try:
                if args.hold_out:
                    held.append(_test(m, i, steps))
                else:
                    v, kept = _without_sandbox(
                        lambda i=i: m.apply(
                            i, steps, part=args.part, keep_modelled=args.keep_modelled
                        )
                    )
                    results.append(_step(m, i, v, kept))
            except StepRefused as error:
                refused.append(
                    Refusal(
                        structure_id=i,
                        reason=_coded("step", error.code),
                        detail=error.detail or None,
                    )
                )
        if refused and not (results or held) and len(ids) == 1:
            r = refused[0]
            raise _refused(StepRefused(r.reason.code, r.detail or ""))
        return ModelApplyOut(
            results=results, held_out=held, refused=refused, steps_left=_left(m),
            held_out_note=phrases.say("note", "holdout") if held else None,
        )  # fmt: skip


def model_script(ctx: Context, args: ModelScriptIn) -> ModelApplyOut:
    with _open(ctx, args.workspace_id) as m:
        dry = args.dry_run
        ids = known(m.state.ids, args.structure_ids) if dry else _may_go_on(m, args.structure_ids)
        if dry and m.state.dry_runs >= MAX_DRY_RUNS:
            raise ToolError("dry_run_budget_exhausted")
        try:
            if args.hold_out:
                return ModelApplyOut(
                    held_out=[_test(m, ids[0], code=args.code)], steps_left=_left(m),
                    held_out_note=phrases.say("note", "holdout"), printed=m.printed or None,
                )  # fmt: skip
            made, printed = _without_sandbox(
                lambda: m.script(args.code, ids, keep_modelled=args.keep_modelled, dry=dry)
            )
        except StepRefused as error:
            raise _refused(error, m.printed) from None
        return ModelApplyOut(
            results=[_step(m, i, v, kept, dry) for i, v, kept in made],
            printed=printed or None,
            dry_run=dry or None,
            dry_runs_left=MAX_DRY_RUNS - m.state.dry_runs if dry else None,
            steps_left=_left(m),
        )


def model_verify(ctx: Context, args: ModelVerifyIn) -> ModelVerifyOut:
    with _open(ctx, args.workspace_id) as m:
        back = {k: i for i, k in m.state.ids.items()}
        verdict = verify(m.run, m.candidate())
        parts = []
        for v in verdict.parts:
            i = back[v.key]
            parts.append(PartSaid(**_part(m, i, v, m.state.parts[i][v.part].history)))
        note = None if parts else phrases.say("note", "nothing_accepted")
        return ModelVerifyOut(parts=parts, note=note)


def model_undo(ctx: Context, args: ModelUndoIn) -> ModelUndoOut:
    with _open(ctx, args.workspace_id) as m:
        changed = m.drop(args.structure_id, args.part)
        return ModelUndoOut(
            structure_id=args.structure_id, part=args.part, changed=changed,
            note=phrases.say("note", "undone"),
        )  # fmt: skip


# -- handing in and auditing -------------------------------------------------

AUDIT = "audit.json"
SUBMITTED = "submitted"
SUBMITTED_BEFORE = "submitted-before"


def _audit(folder: Path) -> dict[str, Any]:
    """What the auditor decided: ``{"parts": {"s3 main": {decision, reasons, sha256, round}}}``.

    ``auditors`` are the models that decided. A decision names its own by position."""
    path = folder / AUDIT
    if not path.is_file():
        return {"parts": {}, "round": 0}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_audit(folder: Path, record: dict[str, Any]) -> None:
    path = folder / AUDIT
    path.with_suffix(".tmp").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    path.with_suffix(".tmp").replace(path)


def _in_force(m: Modelling, record: dict[str, Any]) -> dict[tuple[str, str], InForce]:
    """The audit's decisions about the parts handed in now.

    A decision holds for one mesh. When the mesh changed, a request for a correction is met, and an
    acceptance lapses: the part counts as the scripts judge it and as not audited. A rejection
    stays until the auditor has looked again.
    """
    found: dict[tuple[str, str], InForce] = {}
    for part in _submitted(m).parts:
        said = record["parts"].get(f"{_id(m, part.key)} {part.part}")
        if said is None:
            continue
        if said["sha256"] == part.sha256:
            found[part.key, part.part] = said["decision"]
        elif said["decision"] in ("reject", "rejected_before"):
            found[part.key, part.part] = "rejected_before"
    return found


def _corrected(m: Modelling, record: dict[str, Any]) -> list[str]:
    names = {f"{_id(m, p.key)} {p.part}": p.sha256 for p in _submitted(m).parts}
    return [
        n for n, said in record["parts"].items()
        if said["decision"] == "correct" and names.get(n, said["sha256"]) != said["sha256"]
    ]  # fmt: skip


def _id(m: Modelling, key: str) -> str:
    return next(i for i, k in m.state.ids.items() if k == key)


def _submitted(m: Modelling) -> CandidateManifest:
    if not m.state.submissions:
        raise ToolError("nothing_submitted")
    return CandidateManifest.load(m.folder / SUBMITTED)


def _write_model(m: Modelling, record: dict[str, Any]) -> AgentModel:
    """The current version, and its copy among all that were handed in."""
    audit = _in_force(m, record)
    said = [record["parts"][f"{_id(m, key)} {part}"] for key, part in audit]
    at = sorted({s["auditor"] for s in said if s.get("auditor") is not None})
    with _locked(m.folder.parent):  # another workspace of this run writes the same folder
        made = merge(
            m.run, m.folder / SUBMITTED, m.run.path / AGENT_FOLDER, audit=audit,
            auditors=[Worker(**record["auditors"][n]) for n in at],
            audit_rounds=record["round"], version=m.state.version,
        )  # fmt: skip
        if m.state.version is not None:
            keep(m.run.path, m.state.version)
    return made


def _is_latest(m: Modelling) -> bool:
    """Whether the version of this run that was handed in last came from this workspace."""
    latest = m.folder.parent / "latest.json"
    return latest.is_file() and json.loads(latest.read_text("utf-8"))["workspace"] == m.folder.name


def _auditor(m: Modelling, record: dict[str, Any]) -> int | None:
    """The position of the model that audits now in the record's list. None: not known."""
    if m.worker is None:
        return None
    known_ = [Worker(**w) for w in record.get("auditors", [])]
    position = m.worker.note_in(known_)
    record["auditors"] = [w.model_dump() for w in known_]
    return position


def model_submit(ctx: Context, args: ModelSubmitIn) -> ModelSubmitOut:
    with _open(ctx, args.workspace_id) as m:
        m.sign()
        _keep_the_last(m)
        m.candidate(SUBMITTED, submission=m.state.submissions + 1)
        m.state.submissions += 1
        with _locked(m.folder.parent):  # it may have to keep the current version first
            m.state.version = reserve(m.run.path)
        m.save()
        record = _audit(m.folder)
        made = _write_model(m, record)
        latest = {"workspace": m.folder.name, "submission": m.state.submissions, "time": now()}
        (m.folder.parent / "latest.json").write_text(json.dumps(latest) + "\n", encoding="utf-8")
        not_used = [
            PartSaid(**_part(m, _id(m, r.key), _as_verdict(r.key, p), p.history))
            for r in made.structures
            for p in r.parts
            if p.node is None
        ]
        return ModelSubmitOut(
            submission=m.state.submissions, changed=made.changed, note=made.note,
            counts=dict(made.counts), not_used=not_used, corrected=_corrected(m, record),
            audit=_coded("audit", made.audit),
        )  # fmt: skip


def _keep_the_last(m: Modelling) -> None:
    """Before another version takes its place: the one that an auditor opened last, or the first
    there was. The looks compare the next one with it."""
    last, before = m.folder / SUBMITTED, m.folder / SUBMITTED_BEFORE
    if last.is_dir() and (_opened(m, _audit(m.folder)) or not before.is_dir()):
        shutil.rmtree(before, ignore_errors=True)
        shutil.copytree(last, before)


def _as_verdict(key: str, p: Any) -> PartVerdict:
    return PartVerdict(
        key=key, part=p.part, role=p.role, decision=p.decision,
        reasons=[r.code for r in p.reasons], cautions=[c.code for c in p.cautions],
        numbers=p.numbers, basis=p.basis,
    )  # fmt: skip


def _objections(m: Modelling, record: dict[str, Any]) -> list[AuditSaid]:
    held = {f"{_id(m, key)} {part}": d for (key, part), d in _in_force(m, record).items()}
    return [
        _audit_said(name, said)
        for name, said in record["parts"].items()
        if held.get(name, "no_objection") != "no_objection"
    ]


def _version(m: Modelling) -> list[PartInVersion]:
    """What the files hold now, if they were written from this workspace."""
    if not _is_latest(m):
        return []
    given = {(p.key, p.part): p.sha256 for p in _submitted(m).parts}
    now_ = {(m.key(i), n): p.sha256 for i, kept in m.state.parts.items() for n, p in kept.items()}
    return [
        PartInVersion(
            structure_id=_id(m, s.key), part=p.part, used=p.node is not None,
            decision=_decided(
                p.decision, [r.code for r in p.reasons], p.basis and p.basis.people
            ),
            reasons=[_coded("reason", r.code) for r in p.reasons],
            as_in_workspace=given.get((s.key, p.part)) == now_.get((s.key, p.part)),
        )
        for s in AgentModel.load(m.run.path / AGENT_FOLDER).structures
        for p in s.parts
    ]  # fmt: skip


def _audit_said(name: str, said: dict[str, Any]) -> AuditSaid:
    structure_id, part = name.split(" ")
    return AuditSaid(
        structure_id=structure_id, part=part, decision=said["decision"],
        reasons=[_coded("audit_reason", r) for r in said["reasons"]],
    )  # fmt: skip


def _opened(m: Modelling, record: dict[str, Any]) -> bool:
    """Whether an auditor has read the version handed in last."""
    return m.state.submissions in record.get("seen", {}).values()


def _kept_on_request(m: Modelling, structure_id: str, v: PartVerdict) -> bool | None:
    """The record holds what was kept. What does not count as measured is kept only if the call
    said ``keep_modelled``."""
    estimates = ("modelled", "illustration", "inferred")
    if v.decision not in estimates:
        return None
    return any(
        s.kept and s.decision in estimates and (s.structure, s.part) == (structure_id, v.part)
        for s in m.state.steps
    )


def model_status(ctx: Context, args: ModelStatusIn) -> ModelStatusOut:
    with _open(ctx, args.workspace_id) as m:
        record = _audit(m.folder)
        audit, version = None, []
        if m.state.submissions:
            version = _version(m)
            parts = [(p.key, p.part) for p in _submitted(m).parts]
            audit = _coded("audit", audit_state(_in_force(m, record), parts))
        changed = [f"{i} {p}" for i, kept in m.state.parts.items() for p in kept]
        same = [f"{v.structure_id} {v.part}" for v in version if v.as_in_workspace]
        gone = [n for v in version if (n := f"{v.structure_id} {v.part}") not in changed]
        return ModelStatusOut(
            steps=[
                StatusStep(
                    number=s.number, kind=s.kind, structure_id=s.structure, part=s.part,
                    decision=s.decision, reasons=s.reasons, kept=s.kept,
                )
                for s in m.state.steps[-40:]
            ],
            steps_left=_left(m),
            changed_parts=changed,
            submissions=m.state.submissions,
            audit=audit,
            audit_opened=_opened(m, record) if m.state.submissions else None,
            asked=_objections(m, record) if m.state.submissions else [],
            version=version,
            not_handed_in=[n for n in changed if n not in same] + gone,
        )  # fmt: skip


def _not_the_modeller(ctx: Context, m: Modelling) -> None:
    if m.state.opened_by == ctx.session.name:
        raise ToolError("own_work")


def audit_get(ctx: Context, args: AuditGetIn) -> AuditGetOut:
    record, report = load_report(ctx, args.report_id)
    path = ctx.workspace.run_dir(record.key) / FOLDER / "latest.json"
    if not path.is_file():
        raise ToolError("nothing_submitted")
    name = json.loads(path.read_text(encoding="utf-8"))["workspace"]
    token = ctx.session.issue("mw", f"{record.key}/{name}")
    facts = build_facts(report)
    names = {s.id: wording.structure_name(facts, s) for s in facts.structures}
    with _open(ctx, token) as m:
        _not_the_modeller(ctx, m)
        audit = _audit(m.folder)
        verdict = verify(m.run, m.folder / SUBMITTED)  # measured again, from the files
        handed_in = _submitted(m).parts
        steps = {(p.key, p.part): _made_with(p.history) for p in handed_in}
        parts, used = [], set()
        for given in handed_in:
            i, v = _id(m, given.key), verdict.part(given.key, given.part)
            said = audit["parts"].get(f"{i} {given.part}")
            same = said is not None and said["sha256"] == given.sha256
            said = _audit_said(f"{i} {given.part}", said) if said else None
            about = _part(m, i, v, given.history)
            twin = _twin(m, given.key, given.part, steps)
            signs = rules.signs(v, [g.code for g in about["gains"]], _pieces(m, given.key))
            if twin and given.part == MAIN and twin.made_with != steps[given.key, MAIN]:
                signs.append("pair_treated_differently")
            used |= {r.number for r in about["readings"]}
            parts.append(
                AuditPart(
                    **about,
                    name=names[i],
                    made_with=steps[given.key, given.part],
                    signs=signs,
                    kept_on_request=_kept_on_request(m, i, v),
                    pieces=_pieces(m, given.key),
                    pieces_joined=_joined(m, given.key, verdict.parts),
                    **_grid(m, i),
                    pair=twin,
                    earlier=said if same else None,
                    asked_before=None if same else said,
                )
            )
        present = {f"{_id(m, p.key)} {p.part}" for p in handed_in}
        withdrawn = [_audit_said(n, d) for n, d in audit["parts"].items() if n not in present]
        audit.setdefault("seen", {})[ctx.session.name] = m.state.submissions
        _write_audit(m.folder, audit)
        return AuditGetOut(
            workspace_id=token, submission=m.state.submissions,
            round=min(audit["round"] + 1, ROUNDS + 1), rounds=ROUNDS + 1, parts=parts,
            withdrawn=withdrawn,
            reasons=[_coded("audit_reason", r) for r in AUDIT_REASONS],
            numbers=[_coded("number", c) for c in phrases.codes("number") if c in used],
        )  # fmt: skip


def _made_with(history: list[Step]) -> list[str]:
    return [" ".join([s.script, *(f"{k}={x}" for k, x in s.parameters.items())]) for s in history]


def _pieces(m: Modelling, key: str) -> int:
    return int(m.run.numbers(key)["pieces"])


def _joined(m: Modelling, key: str, verdicts: list[PartVerdict]) -> int:
    """Pieces that are left when every accepted bridge joins the two it was made for."""
    count = _pieces(m, key)
    group = list(range(count + 1))
    for v in verdicts:
        joins = v.numbers.get("joins")
        if v.key == key and v.role == "bridge" and v.decision != "rejected" and joins:
            a, b = (group[int(n)] for n in str(joins).split("-"))
            group = [a if g == b else g for g in group]
    return len(set(group[1:]))


def _twin(m: Modelling, key: str, part: str, steps: dict[Any, list[str]]) -> Twin | None:
    """The structure of the same name on the other side, if this model shows it."""
    side = m.run.structure(key).side
    if side is None:
        return None
    other = key.replace(side, "right" if side == "left" else "left")
    if other == key or other not in m.state.ids.values():
        return None
    return Twin(
        structure_id=_id(m, other), pieces=_pieces(m, other), made_with=steps.get((other, part), [])
    )


def audit_decide(ctx: Context, args: AuditDecideIn) -> AuditDecideOut:
    with _open(ctx, args.workspace_id) as m:
        _not_the_modeller(ctx, m)
        record = _audit(m.folder)
        seen = record.get("seen", {}).get(ctx.session.name)
        if seen != m.state.submissions or not _is_latest(m):
            raise StepRefused("submission_changed")
        given = {f"{_id(m, p.key)} {p.part}": p.sha256 for p in _submitted(m).parts}
        unknown = [d for d in args.decisions if f"{d.structure_id} {d.part}" not in given]
        if unknown:
            raise ToolError(
                "unknown_part", parts=[f"{d.structure_id} {d.part}" for d in unknown[:10]]
            )
        fresh = record.get("submission") != m.state.submissions
        if fresh:
            record["round"] += 1
            record["submission"] = m.state.submissions
        if record["round"] > ROUNDS and any(d.decision == "correct" for d in args.decisions):
            raise ToolError("last_audit_round")
        kept, auditor = [], _auditor(m, record)
        for d in args.decisions:
            name = f"{d.structure_id} {d.part}"
            before = record["parts"].get(name)
            if before and before["sha256"] == given[name] and _less_careful(d, before):
                kept.append(name)  # only a changed part ends an objection: a model cannot raise
                continue
            record["parts"][name] = {
                "decision": d.decision, "reasons": list(d.reasons), "sha256": given[name],
                "submission": m.state.submissions, "by": ctx.session.name, "auditor": auditor,
            }  # fmt: skip
        _write_audit(m.folder, record)
        made = _write_model(m, record)
        waiting = [n for n, sha in given.items() if record["parts"].get(n, {}).get("sha256") != sha]
        return AuditDecideOut(
            audit=_coded("audit", made.audit), counts=dict(made.counts), not_yet=waiting,
            kept_earlier=kept,
        )  # fmt: skip


_CAREFUL = ("no_objection", "care", "correct", "reject")


def _less_careful(now_: Any, before: dict[str, Any]) -> bool:
    return _CAREFUL.index(now_.decision) < _CAREFUL.index(before["decision"])


def always(ctx: Context, args: BaseModel) -> bool:
    return True


def specs(spec: Any) -> tuple[Any, ...]:
    """The entries of the table of tools. ``spec`` is ``handlers.ToolSpec``."""

    def tool(
        name: str, handler: Any, given: Any, answer: Any, description: str, **more: Any
    ) -> Any:
        return spec(
            name=name, handler=handler, input=given, output=answer, description=description,
            available=sandbox.workshop_present, max_result_bytes=400_000, **more,
        )  # fmt: skip

    return (
        tool(
            "model_open", model_open, ModelOpenIn, ModelOpenOut,
            "Open a modelling workspace on the 3D model of a report, or return to yours. You work on "
            "copies: the measured model never changes, and sizes and sides always come from the scan. "
            "Returns each structure's id, name and what its slices are like; 'cut_by_scan' is about "
            "the first and the last slice only, unlike 'partial' in get_report. Read "
            "model_operations next.",
            read_only=False,
        ),
        tool(
            "model_operations", model_operations, ModelOperationsIn, ModelOperationsOut,
            "List the modelling operations with their parameters and ranges, the numbers the checks "
            "measure, their limits and what a script may use. Takes no arguments. It is the same in "
            "every session, so read it once.",
        ),
        tool(
            "model_apply", model_apply, ModelApplyIn, ModelApplyOut,
            "Run operations of the library on one or more structures. Each result is checked at once "
            "against the scan's slices and kept only if it still counts as measured; an estimate, a "
            "bridge, a ghost or an inferred part is kept only with keep_modelled. 'gains' says what a script found "
            "better than before. 'readings' lists the numbers with their limits, the closest one "
            "first: use them to correct. With hold_out nothing is changed; you learn how well this "
            "way of filling the gaps predicts slices it was not shown. Say 'decision', 'reasons' and "
            "'cautions' in their own words.",
            read_only=False,
        ),
        tool(
            "model_script", model_script, ModelScriptIn, ModelApplyOut,
            "Run a Python script of your own on one or more structures, in Blender, inside a closed "
            "box. Only when no operation of the library can do it. Needs a person's approval. The "
            "result goes through the same checks as model_apply, and what your script printed comes "
            "back in 'printed', also when it failed or saved nothing. With dry_run nothing is kept: "
            "you learn what the checks would say.",
            needs_approval=always, read_only=False, max_argument_bytes=40_000,
        ),
        tool(
            "model_verify", model_verify, ModelVerifyIn, ModelVerifyOut,
            "Measure every changed part again, from its files, with all numbers and limits. Do this "
            "before model_submit and look for the number closest to its limit. Nothing is changed.",
        ),
        tool(
            "model_undo", model_undo, ModelUndoIn, ModelUndoOut,
            "Put a structure back to its measured surface, or remove a part you added. Use it when a "
            "step was kept that you do not want. The step stays in the record. A version that was "
            "handed in keeps the part until the next model_submit.",
            read_only=False,
        ),
        tool(
            "model_submit", model_submit, ModelSubmitIn, ModelSubmitOut,
            "Hand in your version. Needs a person's approval. The scripts judge every part again and "
            "write a second model beside the measured one; a rejected part falls back to the measured "
            "surface. Quote 'note' and 'audit' to the person. A second agent can then audit it: "
            "'not_audited' here means that nobody has looked at the new version yet.",
            needs_approval=always, read_only=False,
        ),
        tool(
            "model_status", model_status, ModelStatusIn, ModelStatusOut,
            "Show your last steps, the parts that differ from the measured model and, after "
            "model_submit, what the second agent asked for and which parts the version that a person "
            "sees now holds. 'audit_opened' says whether that agent has read this version. Look here "
            "before you go on, and before you say what is in that version. Nothing is changed.",
        ),
        tool(
            "audit_get", audit_get, AuditGetIn, AuditGetOut,
            "For the second agent, in a session of its own: get the version that was handed in, "
            "measured again from its files. You see numbers, limits and the steps taken, and no word "
            "from the agent that made it. 'signs' says where to look first, 'withdrawn' which parts "
            "you decided on are gone. Then answer with audit_decide.",
        ),
        tool(
            "audit_decide", audit_decide, AuditDecideIn, AuditDecideOut,
            "Decide on parts of the version from audit_get. You can only take away: a part you reject "
            "or want corrected falls back to the measured surface, and nothing you say makes a part "
            "count for more, and on a part that has not changed your more careful decision stays. Give a "
            "reason from the list with everything except 'no_objection'. The "
            "model is written again at once. Refused if another version was handed in since your "
            "audit_get: read that one first.",
            read_only=False,
        ),
    )  # fmt: skip
