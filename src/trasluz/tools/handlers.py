"""What each tool does. Validation, policy, approval and logging happen in ``registry``."""

from __future__ import annotations

import os
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from trasluz.core.hashing import HashMismatch, verify_sidecar, write_sidecar
from trasluz.core.report import FidelityReport
from trasluz.explain import (
    ExplainRequest,
    FactsError,
    build_facts,
    explain,
    finish_exchange,
    prepare_exchange,
)
from trasluz.explain.exchange import RESPONSE_FILE
from trasluz.explain.facts import structure_ids
from trasluz.explain.render import expansions
from trasluz.ingest import IngestError, SeriesRecord, StudyRecord
from trasluz.run import GLB_NAME, REPORT_NAME, RunResult, run_study
from trasluz.segment.settings import SegmentationError
from trasluz.triage.records import TriageRecord

from . import schemas as s
from .errors import ToolError
from .names import with_approved_names
from .policy import DataLevel, Policy, ToolName
from .reasons import Reason, reason, stopped_by, why, why_none
from .workspace import RunRecord, Session, Workspace

PAGE_SIZE = 25
MAX_STACKS = 100
MAX_VIOLATIONS = 40
EXPLAIN_AUDIT = "explain-audit.jsonl"

_SEQUENCES = frozenset(s.StackItem.model_fields["sequence"].annotation.__args__[0].__args__)
_TASK_FOR = {"CT": "total", "MR": "total_mr"}


@dataclass(frozen=True)
class RunRequest:
    """Everything a runner gets. The task comes from an enumeration, never from free text."""

    source: Path
    out_dir: Path
    task: str | None
    stack_id: str | None
    labels: Path | None
    table: Path | None


Runner = Callable[[RunRequest], RunResult]
#: Renders a job description. Raises on failure.
Renderer = Callable[[Path], None]


def pipeline_runner(r: RunRequest) -> RunResult:
    return run_study(
        r.source,
        r.out_dir,
        task=r.task,
        labels_path=r.labels,
        table_path=r.table,
        stack_id=r.stack_id,
    )


@dataclass
class Context:
    workspace: Workspace
    session: Session
    policy: Policy
    runner: Runner = pipeline_runner
    renderer: Renderer | None = None
    #: How long build_model waits before it answers "running". None waits to the end.
    build_wait_s: float | None = None


# -- studies ---------------------------------------------------------------


def list_studies(ctx: Context, _: s.ListStudiesIn) -> s.ListStudiesOut:
    items = []
    for key, entry in ctx.workspace.studies().items():
        run = ctx.workspace.latest_report(key)
        items.append(
            s.StudyItem(
                study_id=ctx.session.issue("st", key),
                kind=entry.data_class,
                report_id=ctx.session.issue("rp", run) if run else None,
            )
        )
    return s.ListStudiesOut(studies=items)


def _listing(ctx: Context, study: str) -> tuple[StudyRecord, TriageRecord]:
    try:
        return ctx.workspace.listing(study)
    except (IngestError, OSError) as error:
        ctx.workspace.log_error("ingest", error)
        raise ToolError("study_unreadable") from None


def _modality(series: SeriesRecord) -> str:
    # The header value is a free string; only known ones pass.
    return series.modality if series.modality in _TASK_FOR else "other"


def list_series(ctx: Context, args: s.ListSeriesIn) -> s.ListSeriesOut:
    key = ctx.session.resolve("st", args.study_id)
    ctx.workspace.study(key)
    study, choice = _listing(ctx, key)
    stacks = []
    chosen_reasons = why_none(study, choice)
    for c in choice.candidates:
        series, stack = study.stack(c.stack_id)
        reasons = why(series, stack, c)
        if c.stack_id == choice.primary:
            chosen_reasons = reasons
        stacks.append(
            s.StackItem(
                stack_id=c.stack_id,
                role=c.role,
                modality=_modality(series),
                sequence=series.sequence if series.sequence in _SEQUENCES else None,
                n_slices=stack.n_slices,
                orientation=stack.orientation,
                shape=stack.shape,
                voxel_size_mm=stack.voxel_size_mm,
                slice_spacing_mm=stack.slice_spacing_mm,
                slice_thickness_mm=stack.slice_thickness_mm,
                best_tier=c.best_tier,
                reasons=reasons,
            )
        )
    return s.ListSeriesOut(
        study_id=args.study_id,
        chosen_stack_id=choice.primary,
        best_possible_tier=choice.best_possible_tier,
        reasons=chosen_reasons,
        stacks=stacks[:MAX_STACKS],
        stacks_not_shown=max(0, len(stacks) - MAX_STACKS),
    )


# -- build -----------------------------------------------------------------


def _preflight(ctx: Context, key: str, args: s.BuildModelIn) -> list[Reason]:
    """Reasons to refuse before anything runs. Rules decide; an agent cannot override them."""
    study, choice = _listing(ctx, key)
    chosen = args.stack_id or choice.primary
    if chosen is None:
        return why_none(study, choice)
    try:
        series, stack = study.stack(chosen)
    except KeyError:
        raise ToolError("unknown_stack", stack_id=chosen) from None
    candidate = choice.candidate(chosen)
    if candidate.role == "rejected":
        return why(series, stack, candidate)
    right = _TASK_FOR.get(series.modality)
    if args.task is not None and right is not None and args.task != right:
        raise ToolError("task_does_not_fit")
    if args.task is None and right is None and ctx.workspace.study(key).labels is None:
        return [reason("no_task")]
    return []


def _existing(ctx: Context, args: s.BuildModelIn) -> RunRecord | None:
    """A finished run, or one that is still going, for exactly this input and these arguments."""
    key = ctx.session.resolve("st", args.study_id)
    ctx.workspace.study(key)
    record = ctx.workspace.run(ctx.workspace.run_key(key, args.stack_id, args.task))
    if record is not None and (record.state == "done" or record.alive):
        return record
    return None


def starts_a_run(ctx: Context, args: s.BuildModelIn) -> bool:
    """Whether this call costs a pipeline run, and so needs a person's approval."""
    key = ctx.session.resolve("st", args.study_id)
    ctx.workspace.study(key)
    return not _preflight(ctx, key, args) and _existing(ctx, args) is None


def build_model(ctx: Context, args: s.BuildModelIn) -> s.BuildModelOut:
    key = ctx.session.resolve("st", args.study_id)
    entry = ctx.workspace.study(key)
    refusal = _preflight(ctx, key, args)
    if refusal:
        return s.BuildModelOut(status="refused", stack_id=args.stack_id, reasons=refusal)
    record = _existing(ctx, args)
    if record is None:
        if not ctx.session.spend("builds", ctx.policy.max_builds):
            raise ToolError("build_budget_exhausted")
        record = _start(ctx, key, args, entry.labels, entry.table)
    if record.state == "running":
        return s.BuildModelOut(status="running", stack_id=args.stack_id)
    if record.state == "failed":
        raise ToolError(record.error_code or "build_failed")
    out = s.BuildModelOut.model_validate(record.outcome)
    if ctx.workspace.report_path(record.key).is_file():
        out.report_id = ctx.session.issue("rp", record.key)
    return out


def _start(
    ctx: Context, study: str, args: s.BuildModelIn, labels: str | None, table: str | None
) -> RunRecord:
    ws = ctx.workspace
    run_key = ws.run_key(study, args.stack_id, args.task)
    shutil.rmtree(ws.run_dir(run_key), ignore_errors=True)  # what an interrupted run left behind
    record = RunRecord(
        key=run_key,
        study=study,
        fingerprint=ws.fingerprint(study),
        state="running",
        started=datetime.now(UTC),
        pid=os.getpid(),
    )
    ws.save_run(record)
    request = RunRequest(
        source=ws.path(ws.study(study).source),
        out_dir=ws.run_dir(run_key) / "out",
        task=args.task,
        stack_id=args.stack_id,
        labels=ws.path(labels) if labels else None,
        table=ws.path(table) if table else None,
    )
    if ctx.build_wait_s is None:
        _execute(ctx, record, request)
    else:
        # Not a daemon: a started run finishes and is recorded even if the client goes away.
        thread = threading.Thread(target=_execute, args=(ctx, record, request))
        thread.start()
        thread.join(ctx.build_wait_s)
    return ws.run(run_key) or record


def _execute(ctx: Context, record: RunRecord, request: RunRequest) -> None:
    ws = ctx.workspace
    try:
        result = ctx.runner(request)
        outcome = _outcome(ws, record.key, request, result)
        done = record.model_copy(
            update={"state": "done", "outcome": outcome.model_dump(mode="json")}
        )
    except Exception as error:  # noqa: BLE001 - the agent gets a code, the operator the error
        ws.log_error("build_model", error)
        code = "build_failed"
        if isinstance(error, SegmentationError):
            code = "segmentation_unavailable"
        elif isinstance(error, HashMismatch):
            code = "integrity_error"
        done = record.model_copy(update={"state": "failed", "error_code": code})
    ws.save_run(done)


def _outcome(
    ws: Workspace, run_key: str, request: RunRequest, result: RunResult
) -> s.BuildModelOut:
    reasons: list[Reason] = []
    if result.report_path is not None:
        original = request.out_dir / REPORT_NAME
        verify_sidecar(original)
        report = with_approved_names(FidelityReport.load(original))
        report.save(ws.report_path(run_key))
        write_sidecar(ws.report_path(run_key))
        if result.status == "stopped":
            reasons = stopped_by(report.study_gates)
    if result.status == "refused":
        reasons = [reason("pipeline_refused")]
    return s.BuildModelOut(
        status=result.status,
        has_3d_model=result.glb_path is not None,
        stack_id=result.stack_id,
        labels_from="supplied_label_map" if request.labels else "segmentation_model",
        structures_by_state=result.states,
        reasons=reasons,
    )


# -- report ----------------------------------------------------------------


def _report(ctx: Context, report_id: str) -> tuple[str, FidelityReport]:
    run_key = ctx.session.resolve("rp", report_id)
    record = ctx.workspace.run(run_key)
    if record is None:
        raise ToolError("unknown_id", id=report_id)
    ctx.workspace.study(record.study)  # the policy may have changed since the id was issued
    return run_key, ctx.workspace.report(run_key)


def _known(ids: dict[str, str], wanted: list[str]) -> list[str]:
    unknown = [i for i in wanted if i not in ids]
    if unknown:
        raise ToolError("unknown_structure", structure_ids=unknown[:10])
    return list(dict.fromkeys(wanted))


def _has_model(ctx: Context, run_key: str) -> bool:
    return (ctx.workspace.run_dir(run_key) / "out" / GLB_NAME).is_file()


def get_report(ctx: Context, args: s.GetReportIn) -> s.GetReportOut:
    run_key, report = _report(ctx, args.report_id)
    facts = build_facts(report)
    ids = structure_ids(report)
    wanted = list(ids) if args.structures is None else _known(ids, args.structures)
    pages = max(1, -(-len(wanted) // PAGE_SIZE))
    if args.page > pages:
        raise ToolError("page_out_of_range", pages=pages)
    shown = set(wanted[(args.page - 1) * PAGE_SIZE : args.page * PAGE_SIZE])
    page = facts.model_copy(
        update={
            "structures": tuple(x for x in facts.structures if x.id in shown),
            "quantities": tuple(
                q for q in facts.quantities if q.structure_id is None or q.structure_id in shown
            ),
        }
    )
    wording = expansions(facts, "clinician")
    return s.GetReportOut(
        report_id=args.report_id,
        page=args.page,
        pages=pages,
        structures_in_report=len(ids),
        has_3d_model=_has_model(ctx, run_key),
        facts=page,
        quantity_texts={q.id: wording[f"n:{q.id}"] for q in page.quantities},
    )


def describe_structure(ctx: Context, args: s.DescribeStructureIn) -> s.DescribeStructureOut:
    _, report = _report(ctx, args.report_id)
    ids = structure_ids(report)
    _known(ids, [args.structure_id])
    # Only this structure's segment is used, so the rest of the report need not be written.
    single = report.model_copy(update={"structures": [report.structure(ids[args.structure_id])]})
    text = explain(single, languages=(args.language,), audience=args.audience)
    return s.DescribeStructureOut(
        report_id=args.report_id,
        structure_id=args.structure_id,
        language=args.language,
        audience=args.audience,
        text=text.text("structure", args.language, ids[args.structure_id]),
        not_assessed=text.text("not_assessed", args.language),
        notice=text.text("notice", args.language),
        needs_human_approval=text.approval_required,
    )


# -- pictures --------------------------------------------------------------


def render_view(ctx: Context, args: s.RenderViewIn) -> s.RenderViewOut:
    run_key, report = _report(ctx, args.report_id)
    ids = structure_ids(report)
    hidden = _known(ids, args.hide)
    if not _has_model(ctx, run_key):
        raise ToolError("no_model")
    shown = {i for i, x in zip(ids, report.structures, strict=True) if x.state != "not_reliable"}
    if not shown - set(hidden):
        raise ToolError("nothing_to_show")
    run_dir = ctx.workspace.run_dir(run_key)
    model = run_dir / "out" / GLB_NAME
    verify_sidecar(model)
    job_id, image_id = (
        ctx.session.issue(k, f"{run_key}/{os.urandom(8).hex()}") for k in ("jb", "im")
    )
    folder = run_dir / "jobs" / job_id
    folder.mkdir(parents=True)
    job = s.StillJob(
        model=str(model),
        out_dir=str(folder / "renders"),
        views=[args.view],
        hide=[ids[i] for i in hidden],
    )
    path = folder / "job.json"
    path.write_text(job.model_dump_json(indent=2) + "\n", encoding="utf-8")
    (folder / "image-id.txt").write_text(image_id + "\n", encoding="ascii")
    status = "job_written"
    if ctx.renderer is not None:
        try:
            ctx.renderer(path)
            status = "rendered"
        except Exception as error:  # noqa: BLE001 - see _execute
            ctx.workspace.log_error("render_view", error)
            status = "render_failed"
    return s.RenderViewOut(
        job_id=job_id, image_id=image_id, status=status, view=args.view, hidden=hidden
    )


# -- text ------------------------------------------------------------------


def _exchange_dir(ctx: Context, run_key: str, name: str) -> Path:
    return ctx.workspace.run_dir(run_key) / "exchanges" / name


def explain_request(ctx: Context, args: s.ExplainRequestIn) -> s.ExplainRequestOut:
    run_key, _ = _report(ctx, args.report_id)
    name = os.urandom(8).hex()
    path = prepare_exchange(
        ctx.workspace.report_path(run_key),
        _exchange_dir(ctx, run_key, name),
        languages=tuple(args.languages),
        audience=args.audience,
        audit_log=ctx.workspace.private / EXPLAIN_AUDIT,
    )
    request = ExplainRequest.model_validate_json(path.read_text(encoding="utf-8"))
    # The facts and the answer's schema are left out: get_report has the first, the input schema
    # of explain_submit the second.
    return s.ExplainRequestOut(
        report_id=args.report_id,
        exchange_id=ctx.session.issue("ex", f"{run_key}/{name}"),
        request_id=request.request_id,
        instructions=request.system,
        audience=request.audience,
        languages=list(request.languages),
        segments=list(request.segments),
        placeholders=request.placeholders,
        allowed_words={lang: " ".join(w) for lang, w in request.allowed_words.items()},
    )


def explain_submit(ctx: Context, args: s.ExplainSubmitIn) -> s.ExplainSubmitOut:
    run_key, _ = _report(ctx, args.report_id)
    owner, _, name = ctx.session.resolve("ex", args.exchange_id).partition("/")
    if owner != run_key:
        raise ToolError("unknown_id", id=args.exchange_id)
    folder = _exchange_dir(ctx, run_key, name)
    try:
        with open(folder / RESPONSE_FILE, "x", encoding="utf-8") as f:
            f.write(args.response.model_dump_json(indent=1) + "\n")
    except FileExistsError:
        raise ToolError("exchange_closed") from None
    result = finish_exchange(
        ctx.workspace.report_path(run_key),
        folder,
        audit_log=ctx.workspace.private / EXPLAIN_AUDIT,
    )
    result.save(folder / "explanation.json")
    return s.ExplainSubmitOut(
        report_id=args.report_id,
        exchange_id=args.exchange_id,
        accepted=not result.fallback,
        violations=list(result.violations[:MAX_VIOLATIONS]),
        violations_total=len(result.violations),
        text_in_use="templates" if result.fallback else "yours",
        needs_human_approval=result.approval_required,
    )


# -- the table of tools ----------------------------------------------------


@dataclass(frozen=True)
class ToolSpec:
    name: ToolName
    description: str
    input: type[BaseModel]
    output: type[BaseModel]
    handler: Callable[[Context, BaseModel], BaseModel]
    level: DataLevel = "L1"
    #: None: never. Otherwise a person approves each call for which this returns True.
    needs_approval: Callable[[Context, BaseModel], bool] | None = None
    read_only: bool = True
    max_argument_bytes: int = 16_000
    max_result_bytes: int = 64_000


INSTRUCTIONS = """\
These tools operate a pipeline that turns a medical imaging study into a checked 3D model. The \
software measures; you choose among the tools and explain what they return.

Usual order: list_studies, list_series, build_model, get_report, then describe_structure, \
render_view or explain_request with explain_submit.

Rules:
- State only what a tool returned. Never add or estimate a number, a side (left or right), a body \
part or a finding, and never correct one.
- Never say or hint that anything is normal, abnormal, healthy or diseased, and give no medical \
advice. This is research and educational software, not a medical device.
- 'stopped' and 'refused' are correct outcomes. Report the reason and stop. Do not try other \
arguments to get past a check; a person must look at it.
- A structure in state 'check_with_care' or 'not_reliable' must be reported with that state.
- Ids are random and valid in this session only. Never invent one. You get no paths, names of \
patients or images; do not ask for them.
- A result with an 'error' code tells you what to do. On 'approval_required' ask the person and wait."""

TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="list_studies",
        level="L0",
        description=(
            "List the imaging studies you may work with. Call it first: the other tools need a "
            "study_id. Takes no arguments. Returns for each study a study_id, its kind (synthetic, "
            "public or personal) and the report_id of its latest finished build, if there is one."
        ),
        input=s.ListStudiesIn,
        output=s.ListStudiesOut,
        handler=list_studies,
    ),
    ToolSpec(
        name="list_series",
        description=(
            "Show which image stacks a study holds and which one the rules chose to build from. "
            "Returns technical facts per stack (kind of scan, slices, voxel size in mm), its role, "
            "the best tier it can support and the reasons. Roles: primary (chosen), fusion (shares "
            "coordinates with the primary), alternative (usable on its own), rejected (cannot be "
            "used). Tiers: A measured, B measured with gaps filled in, C estimated, D illustration. "
            "chosen_stack_id null means that nothing can be built: report the reasons. The first "
            "call on a study reads all its files and can take a minute."
        ),
        input=s.ListSeriesIn,
        output=s.ListSeriesOut,
        handler=list_series,
    ),
    ToolSpec(
        name="build_model",
        description=(
            "Run the pipeline on one study: read, check, label the structures, build the 3D model "
            "and write the report. Give only study_id unless a person asked for another stack or "
            "task. Status: 'complete' (report and 3D model), 'stopped' (a safety check failed: "
            "there is a report but no model), 'refused' (the input cannot be used), 'running' (not "
            "finished: repeat the same call after a few minutes, it does not start again). For "
            "'stopped' and 'refused', tell the person the reasons and do not try to get around "
            "them. A new run needs a person's approval; repeating a finished one returns the same "
            "result at once."
        ),
        input=s.BuildModelIn,
        output=s.BuildModelOut,
        handler=build_model,
        needs_approval=starts_a_run,
        read_only=False,
    ),
    ToolSpec(
        name="get_report",
        description=(
            "Read the checked facts of a build, 25 structures per page. Each structure has an id, "
            "names in English and Spanish, a side, a tier, a state, reason codes and the outcome "
            "per check. States: 'consistent' (all checks passed), 'check_with_care' (a check gave a "
            "warning), 'not_reliable' (not shown in the model). Checks: 1 geometry, 2 orientation, "
            "3 anatomical rules, 4 second model, 5 mesh against outline, 6 geometry lock, 7 human "
            "review. State a number only in the words that 'quantity_texts' gives for it; do not round, "
            "calculate or compare with typical values. Do not give a patient volumes or other "
            "measurements unless they ask. 'not_assessed' lists what the model says nothing about."
        ),
        input=s.GetReportIn,
        output=s.GetReportOut,
        handler=get_report,
    ),
    ToolSpec(
        name="describe_structure",
        description=(
            "Get a ready, checked text about one structure, in English (en) or Spanish (es), for a "
            "patient or a clinician. Prefer it to writing your own sentence. Quote 'text' unchanged "
            "and show 'not_assessed' and 'notice' with it. It works for structures in any state. "
            "needs_human_approval true means that a person approves it before a patient sees it."
        ),
        input=s.DescribeStructureIn,
        output=s.DescribeStructureOut,
        handler=describe_structure,
    ),
    ToolSpec(
        name="render_view",
        description=(
            "Order a still picture of the 3D model from one of six directions, optionally with some "
            "structures hidden. It writes a job for the renderer and returns a job_id, an image_id "
            "and a status: 'job_written' (a person still has to run the renderer), 'rendered' or "
            "'render_failed'. You never receive the picture, so do not describe it. Fails with "
            "'no_model' when the build was stopped."
        ),
        input=s.RenderViewIn,
        output=s.RenderViewOut,
        handler=render_view,
        read_only=False,
    ),
    ToolSpec(
        name="explain_request",
        description=(
            "Ask for the material to write the whole explanation yourself, instead of the ready "
            "template texts. Needs a person's approval. Returns the rules ('instructions'), the "
            "'segments' to write with their required placeholders and length, what each "
            "placeholder turns into, and the only words you may use. Then send your texts with "
            "explain_submit. If you only need one structure explained, use describe_structure."
        ),
        input=s.ExplainRequestIn,
        output=s.ExplainRequestOut,
        handler=explain_request,
        needs_approval=lambda _ctx, _args: True,
        read_only=False,
        max_result_bytes=400_000,
    ),
    ToolSpec(
        name="explain_submit",
        description=(
            "Hand in the texts for an explain_request, once per exchange_id. 'response' holds "
            "request_id (copied), model (your exact model name) and one entry in 'segments' per "
            "requested segment with the same section and structure_id. Facts appear only as "
            "placeholders such as {{name:s1}}; never write a digit, number word, side or body part "
            "yourself. A checker accepts or rejects the whole answer. If it is rejected, the "
            "template texts are used and 'violations' says why; to try again start a new "
            "explain_request. Accepted text still needs a person's approval before it is shown."
        ),
        input=s.ExplainSubmitIn,
        output=s.ExplainSubmitOut,
        handler=explain_submit,
        read_only=False,
        max_argument_bytes=1_000_000,
    ),
)

#: Exceptions of the pipeline that have their own code.
KNOWN_ERRORS: tuple[tuple[type[Exception], str], ...] = (
    (FactsError, "report_inconsistent"),
    (HashMismatch, "integrity_error"),
    (IngestError, "study_unreadable"),
)

__all__ = ["INSTRUCTIONS", "KNOWN_ERRORS", "TOOLS", "Context", "RunRequest", "ToolSpec"]
