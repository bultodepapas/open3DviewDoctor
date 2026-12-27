"""The tools with which one agent models and another one audits. The rules are in trasluz.modeler.

A workspace belongs to one report. Its files live in the run's private folder:

    runs/KEY/modelling/NAME/      the agent's workspace: parts, steps, candidate, audit.json
    runs/KEY/out/agent/           model-agent.glb and agent-model.json, written by model_submit

Neither agent ever gets a path, a picture or a mesh. What counts as measured is decided by
trasluz.modeler.rules alone; an audit can only take away.
"""

from __future__ import annotations

import fcntl
import json
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from trasluz.explain import build_facts
from trasluz.explain.facts import structure_ids
from trasluz.modeler import phrases, rules, sandbox
from trasluz.modeler.merge import AuditDecision, audit_state, merge
from trasluz.modeler.records import MAIN, CandidateManifest, PartVerdict
from trasluz.modeler.rundir import RunFolder
from trasluz.modeler.verify import verify
from trasluz.modeler.workspace import Modelling, StepRefused, checked, operations

from . import wording
from .context import Context, has_model, known, load_report
from .errors import ToolError
from .schemas import ReportId, StructureId
from .wording import Coded, Text
from .workspace import now

FOLDER = "modelling"
#: Where the merged model goes, inside the run's folder.
AGENT_FOLDER = "agent"
MAX_STEPS = 400
MAX_AT_ONCE = 24
MAX_CODE = 20_000
MAX_READINGS = 5
#: Corrections an auditor may ask for. After the last one a part is taken or left.
ROUNDS = 2
#: The auditor's reasons are codes, so that no free text passes from one agent to the other.
AUDIT_REASONS = (
    "close_to_limit", "no_benefit", "looks_like_local_change", "too_much_modelled",
    "pair_treated_differently", "numbers_missing",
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
        description="'main' is the structure itself. A bridge or a ghost needs a name of its own, "
        "for example 'bridge1'.",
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
        "is changed. The first operation must then be 'rebuild' or 'tube'.",
    )
    keep_modelled: bool = Field(
        default=False,
        description="true also keeps a result that no longer counts as measured. Only when a "
        "person wants an estimate shown.",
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

    @model_validator(mode="after")
    def _one_at_a_time(self) -> ModelScriptIn:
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


class PartSaid(_Model):
    structure_id: str
    part: str
    kind: Literal["surface", "estimate", "bridge", "ghost"]
    decision: Coded
    reasons: list[Coded] = Field(default_factory=list)
    cautions: list[Coded] = Field(default_factory=list)
    readings: list[Reading] = Field(description="Closest to its limit first.")
    worst_slice: int | None = Field(
        default=None, description="Number of the scan's slice nearest to the largest departure."
    )


class StepSaid(PartSaid):
    kept: Coded


class HeldOut(_Model):
    structure_id: str
    error_mm: float = Field(description="Of the way you gave, at slices it was not shown.")
    pipeline_error_mm: float | None = Field(
        default=None, description="Of the measured surface's way."
    )
    better: bool | None = Field(default=None, description="By more than 3 percent.")


class Refusal(_Model):
    structure_id: str
    reason: Coded
    detail: str | None = Field(default=None, description="For you, not for the person.")


class OpenStructure(_Model):
    structure_id: str
    name: Text
    pixel_mm: float
    interval_mm: float = Field(description="Between the scan's slices.")
    slices: int = Field(description="Slices that show the structure.")
    pieces: int
    triangles: int
    cut_by_scan: bool = Field(description="It reaches the first or the last slice.")


class ModelOpenOut(_Model):
    workspace_id: str
    note: Text
    structures: list[OpenStructure]
    steps_left: int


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
    steps_left: int


class ModelVerifyOut(_Model):
    parts: list[PartSaid] = Field(description="Every part that differs from the measured model.")
    note: Text | None = None


class ModelUndoOut(_Model):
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
    audit: Coded


class StatusStep(_Model):
    number: int
    kind: str
    structure_id: str
    part: str
    decision: str
    reasons: list[str] = Field(default_factory=list)
    kept: bool


class ModelStatusOut(_Model):
    steps: list[StatusStep] = Field(description="The last 40.")
    steps_left: int
    changed_parts: list[str] = Field(description="As 's3 main'.")
    submissions: int
    audit: Coded | None = Field(default=None, description="Absent: nothing was handed in yet.")
    asked: list[AuditSaid] = Field(
        default_factory=list, description="What the second agent did not simply accept."
    )


class AuditPart(PartSaid):
    name: Text
    made_with: list[str] = Field(description="The steps, in order.")
    earlier: AuditSaid | None = Field(default=None, description="Your decision on this same part.")


class AuditGetOut(_Model):
    workspace_id: str
    submission: int
    round: int = Field(description="In the last round 'correct' is no longer possible.")
    rounds: int
    parts: list[AuditPart]
    reasons: list[Coded] = Field(description="The reasons you can give.")


class AuditDecideOut(_Model):
    audit: Coded
    counts: dict[str, int]
    not_yet: list[str] = Field(description="Parts without a decision, as 's3 main'.")


# -- helpers -----------------------------------------------------------------


def _coded(section: str, code: str) -> Coded:
    return Coded(code=code, text=phrases.say(section, code))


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
            yield Modelling(folder, RunFolder(ctx.workspace.run_dir(key) / "out"))
        except StepRefused as error:
            raise _refused(error) from None


def _refused(error: StepRefused) -> ToolError:
    details: dict[str, Any] = {"reason": _coded("step", error.code).model_dump()}
    if error.detail:
        details["detail"] = error.detail
    return ToolError("step_refused", **details)


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


def _part(structure_id: str, v: PartVerdict) -> dict[str, Any]:
    worst = v.numbers.get("worst_slice")
    return {
        "structure_id": structure_id,
        "part": v.part,
        "kind": v.role,
        "decision": _coded("decision", v.decision),
        "reasons": [_coded("reason", r) for r in v.reasons],
        "cautions": [_coded("caution", c) for c in v.cautions],
        "readings": [
            Reading(
                number=r.number, value=_round(r.value),
                limit_measured=_round(r.keep), limit_shown=_round(r.show),
            )
            for r in rules.readings(v)
        ],
        "worst_slice": int(worst) if isinstance(worst, (int, float)) else None,
    }  # fmt: skip


def _step(structure_id: str, v: PartVerdict, kept: bool) -> StepSaid:
    said = _part(structure_id, v)
    said["readings"] = said["readings"][:MAX_READINGS]  # model_verify gives them all
    return StepSaid(**said, kept=_coded("note", "kept" if kept else "not_kept"))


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
                    structure_id=i, name=names[i], pixel_mm=round(e.pixel_mm, 3),
                    interval_mm=round(e.interval_mm, 3), slices=len(shown),
                    pieces=int(m.run.numbers(key)["pieces"]),
                    triangles=len(m.run.measured(key).triangles),
                    cut_by_scan=bool(shown[0] <= first or shown[-1] >= last),
                )
            )  # fmt: skip
        return ModelOpenOut(
            workspace_id=token, note=phrases.say("note", "agent_version"),
            structures=found, steps_left=_left(m),
        )  # fmt: skip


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
on each slice in mm, positive inside; 'affine' takes an index to millimetres. In a hold-out test \
every second slice is taken away and load() gives no surface, so start from the outlines. Roles: \
surface, estimate, bridge, ghost; the last two need a part name of their own."""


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


def _held_out(i: str, scores: Any) -> HeldOut:
    ours, pipeline = scores
    better = None if pipeline is None else ours.error_mm < 0.97 * pipeline.error_mm
    return HeldOut(
        structure_id=i, error_mm=round(ours.error_mm, 3),
        pipeline_error_mm=None if pipeline is None else round(pipeline.error_mm, 3), better=better,
    )  # fmt: skip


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
                    held.append(_held_out(i, _without_sandbox(lambda i=i: m.hold_out(i, steps))))
                else:
                    v, kept = _without_sandbox(
                        lambda i=i: m.apply(
                            i, steps, part=args.part, keep_modelled=args.keep_modelled
                        )
                    )
                    results.append(_step(i, v, kept))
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
        ids = _may_go_on(m, args.structure_ids)
        if args.hold_out:
            scores = _without_sandbox(lambda: m.hold_out(ids[0], code=args.code))
            return ModelApplyOut(
                held_out=[_held_out(ids[0], scores)], steps_left=_left(m),
                held_out_note=phrases.say("note", "holdout"),
            )  # fmt: skip
        made, printed = _without_sandbox(
            lambda: m.script(args.code, ids, keep_modelled=args.keep_modelled)
        )
        return ModelApplyOut(
            results=[_step(i, v, kept) for i, v, kept in made],
            printed=printed or None,
            steps_left=_left(m),
        )


def model_verify(ctx: Context, args: ModelVerifyIn) -> ModelVerifyOut:
    with _open(ctx, args.workspace_id) as m:
        back = {k: i for i, k in m.state.ids.items()}
        verdict = verify(m.run, m.candidate())
        parts = [PartSaid(**_part(back[v.key], v)) for v in verdict.parts]
        note = None if parts else phrases.say("note", "nothing_accepted")
        return ModelVerifyOut(parts=parts, note=note)


def model_undo(ctx: Context, args: ModelUndoIn) -> ModelUndoOut:
    with _open(ctx, args.workspace_id) as m:
        changed = m.drop(args.structure_id, args.part)
        return ModelUndoOut(changed=changed, note=phrases.say("note", "undone"))


# -- handing in and auditing -------------------------------------------------

AUDIT = "audit.json"
SUBMITTED = "submitted"


def _audit(folder: Path) -> dict[str, Any]:
    """What the auditor decided: ``{"parts": {"s3 main": {decision, reasons, sha256, round}}}``."""
    path = folder / AUDIT
    if not path.is_file():
        return {"parts": {}, "round": 0}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_audit(folder: Path, record: dict[str, Any]) -> None:
    path = folder / AUDIT
    path.with_suffix(".tmp").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    path.with_suffix(".tmp").replace(path)


def _in_force(m: Modelling, record: dict[str, Any]) -> dict[tuple[str, str], AuditDecision]:
    """The audit's decisions about the parts handed in now.

    A decision holds for one mesh. When the mesh changed, an objection stays until the auditor has
    looked again, and an acceptance lapses.
    """
    found: dict[tuple[str, str], AuditDecision] = {}
    for part in _submitted(m).parts:
        i = _id(m, part.key)
        said = record["parts"].get(f"{i} {part.part}")
        if said is None:
            continue
        if said["sha256"] == part.sha256 or said["decision"] in ("correct", "reject"):
            found[part.key, part.part] = said["decision"]
    return found


def _id(m: Modelling, key: str) -> str:
    return next(i for i, k in m.state.ids.items() if k == key)


def _submitted(m: Modelling) -> CandidateManifest:
    if not m.state.submissions:
        raise ToolError("nothing_submitted")
    return CandidateManifest.load(m.folder / SUBMITTED)


def _write_model(m: Modelling, record: dict[str, Any]):
    return merge(m.run, m.folder / SUBMITTED, m.run.path / AGENT_FOLDER, audit=_in_force(m, record))


def model_submit(ctx: Context, args: ModelSubmitIn) -> ModelSubmitOut:
    with _open(ctx, args.workspace_id) as m:
        m.candidate(SUBMITTED)
        m.state.submissions += 1
        m.save()
        record = _audit(m.folder)
        made = _write_model(m, record)
        latest = {"workspace": m.folder.name, "submission": m.state.submissions, "time": now()}
        (m.folder.parent / "latest.json").write_text(json.dumps(latest) + "\n", encoding="utf-8")
        not_used = [
            PartSaid(**_part(_id(m, r.key), _as_verdict(r.key, p)))
            for r in made.structures
            for p in r.parts
            if p.node is None
        ]
        return ModelSubmitOut(
            submission=m.state.submissions, changed=made.changed, note=made.note,
            counts=dict(made.counts), not_used=not_used, audit=_coded("audit", made.audit),
        )  # fmt: skip


def _as_verdict(key: str, p: Any) -> PartVerdict:
    return PartVerdict(
        key=key, part=p.part, role=p.role, decision=p.decision,
        reasons=[r.code for r in p.reasons], cautions=[c.code for c in p.cautions],
        numbers=p.numbers,
    )  # fmt: skip


def _objections(m: Modelling, record: dict[str, Any]) -> list[AuditSaid]:
    return [
        _audit_said(name, said)
        for name, said in record["parts"].items()
        if said["decision"] != "no_objection"
    ]


def _audit_said(name: str, said: dict[str, Any]) -> AuditSaid:
    structure_id, part = name.split(" ")
    return AuditSaid(
        structure_id=structure_id, part=part, decision=said["decision"],
        reasons=[_coded("audit_reason", r) for r in said["reasons"]],
    )  # fmt: skip


def model_status(ctx: Context, args: ModelStatusIn) -> ModelStatusOut:
    with _open(ctx, args.workspace_id) as m:
        record = _audit(m.folder)
        audit = None
        if m.state.submissions:
            parts = [(p.key, p.part) for p in _submitted(m).parts]
            audit = _coded("audit", audit_state(_in_force(m, record), parts))
        return ModelStatusOut(
            steps=[
                StatusStep(
                    number=s.number, kind=s.kind, structure_id=s.structure, part=s.part,
                    decision=s.decision, reasons=s.reasons, kept=s.kept,
                )
                for s in m.state.steps[-40:]
            ],
            steps_left=_left(m),
            changed_parts=[f"{i} {p}" for i, kept in m.state.parts.items() for p in kept],
            submissions=m.state.submissions,
            audit=audit,
            asked=_objections(m, record),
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
        parts = []
        for given in _submitted(m).parts:
            i, v = _id(m, given.key), verdict.part(given.key, given.part)
            said = audit["parts"].get(f"{i} {given.part}")
            same = said is not None and said["sha256"] == given.sha256
            parts.append(
                AuditPart(
                    **_part(i, v),
                    name=names[i],
                    made_with=[
                        " ".join([s.script, *(f"{k}={x}" for k, x in s.parameters.items())])
                        for s in given.history
                    ],
                    earlier=_audit_said(f"{i} {given.part}", said) if same else None,
                )
            )
        return AuditGetOut(
            workspace_id=token, submission=m.state.submissions,
            round=min(audit["round"] + 1, ROUNDS + 1), rounds=ROUNDS + 1, parts=parts,
            reasons=[_coded("audit_reason", r) for r in AUDIT_REASONS],
        )  # fmt: skip


def audit_decide(ctx: Context, args: AuditDecideIn) -> AuditDecideOut:
    with _open(ctx, args.workspace_id) as m:
        _not_the_modeller(ctx, m)
        record = _audit(m.folder)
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
        for d in args.decisions:
            name = f"{d.structure_id} {d.part}"
            record["parts"][name] = {
                "decision": d.decision, "reasons": list(d.reasons), "sha256": given[name],
                "submission": m.state.submissions, "by": ctx.session.name,
            }  # fmt: skip
        _write_audit(m.folder, record)
        made = _write_model(m, record)
        waiting = [n for n, sha in given.items() if record["parts"].get(n, {}).get("sha256") != sha]
        return AuditDecideOut(
            audit=_coded("audit", made.audit), counts=dict(made.counts), not_yet=waiting
        )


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
            "Returns each structure's id, name and what its slices are like. Read model_operations "
            "next.",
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
            "against the scan's slices and kept only if it still counts as measured. 'readings' lists "
            "the numbers with their limits, the closest one first: use them to correct. With hold_out "
            "nothing is changed; you learn how well this way of filling the gaps predicts slices it "
            "was not shown. Say 'decision', 'reasons' and 'cautions' in their own words.",
            read_only=False,
        ),
        tool(
            "model_script", model_script, ModelScriptIn, ModelApplyOut,
            "Run a Python script of your own on one or more structures, in Blender, inside a closed "
            "box. Only when no operation of the library can do it. Needs a person's approval. The "
            "result goes through the same checks as model_apply, and what your script printed comes "
            "back in 'printed'.",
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
            "step was kept that you do not want. The step stays in the record.",
            read_only=False,
        ),
        tool(
            "model_submit", model_submit, ModelSubmitIn, ModelSubmitOut,
            "Hand in your version. Needs a person's approval. The scripts judge every part again and "
            "write a second model beside the measured one; a rejected part falls back to the measured "
            "surface. Quote 'note' and 'audit' to the person. A second agent can then audit it.",
            needs_approval=always, read_only=False,
        ),
        tool(
            "model_status", model_status, ModelStatusIn, ModelStatusOut,
            "Show your last steps, the parts that differ from the measured model and, after "
            "model_submit, what the second agent asked for. Look here before you go on. Nothing is "
            "changed.",
        ),
        tool(
            "audit_get", audit_get, AuditGetIn, AuditGetOut,
            "For the second agent, in a session of its own: get the version that was handed in, "
            "measured again from its files. You see numbers, limits and the steps taken, and no word "
            "from the agent that made it. Then answer with audit_decide.",
        ),
        tool(
            "audit_decide", audit_decide, AuditDecideIn, AuditDecideOut,
            "Decide on parts of the version from audit_get. You can only take away: a part you reject "
            "or want corrected falls back to the measured surface, and nothing you say makes a part "
            "count for more. Give a reason from the list with everything except 'no_objection'. The "
            "model is written again at once.",
            read_only=False,
        ),
    )  # fmt: skip
