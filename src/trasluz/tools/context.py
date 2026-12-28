"""What the handlers share: the state of a session and the way to a report."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from trasluz.core.gates import Outcome
from trasluz.core.recipe import STANDARD, Reconstruction
from trasluz.core.report import FidelityReport
from trasluz.explain import Facts, build_facts
from trasluz.run import GLB_NAME, RunResult, run_study

from . import wording
from .errors import ToolError
from .policy import Policy
from .wording import Coded
from .workspace import RunRecord, Session, Workspace


@dataclass(frozen=True)
class RunRequest:
    """Everything a runner gets. The task comes from an enumeration, never from free text."""

    source: Path
    out_dir: Path
    task: str | None
    stack_id: str | None
    labels: Path | None
    table: Path | None
    #: Output folders of earlier runs of the same study, the newest first.
    earlier_runs: tuple[Path, ...] = ()


Runner = Callable[[RunRequest], RunResult]
#: Renders a job description. Raises on failure.
Renderer = Callable[[Path], None]
#: Who starts the renderer for an order: a person by hand, or the program around these tools.
RenderedBy = Literal["person", "service"]


def pipeline_runner(r: RunRequest, *, reconstruction: Reconstruction = STANDARD) -> RunResult:
    return run_study(
        r.source,
        r.out_dir,
        task=r.task,
        labels_path=r.labels,
        table_path=r.table,
        stack_id=r.stack_id,
        earlier_runs=r.earlier_runs,
        reconstruction=reconstruction,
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
    #: Set per call by the registry: a person allowed this very call to look past an earlier stop.
    past_stop: bool = False
    #: Set per call by the registry: names the approval that would allow it.
    approval_id: str | None = None
    #: Said in the text of an order that waits. Whoever embeds the tools knows it; nothing here does.
    rendered_by: RenderedBy = "person"
    #: Runs of the same study kept in other workspaces, for ``RunRequest.earlier_runs``.
    earlier_runs: tuple[Path, ...] = ()


def load_report(ctx: Context, report_id: str) -> tuple[RunRecord, FidelityReport]:
    run_key = ctx.session.resolve("rp", report_id)
    record = ctx.workspace.run(run_key)
    if record is None:
        raise ToolError("unknown_id", id=report_id)
    ctx.workspace.study(record.study)  # the policy may have changed since the id was issued
    return record, ctx.workspace.report(run_key)


def kind_of(ctx: Context, record: RunRecord) -> str:
    return ctx.workspace.study(record.study).data_class


def known(ids: dict[str, str], wanted: list[str]) -> list[str]:
    unknown = [i for i in wanted if i not in ids]
    if unknown:
        raise ToolError("unknown_structure", structure_ids=unknown[:10])
    return list(dict.fromkeys(wanted))


def has_model(ctx: Context, run_key: str) -> bool:
    return (ctx.workspace.run_dir(run_key) / "out" / GLB_NAME).is_file()


#: Check of the segmentation stage that marks a label of its low-resolution model.
PREVIEW_CHECK = "segmentation_preview"


def is_preview(report: FidelityReport) -> bool:
    return any(g.check == PREVIEW_CHECK for x in report.structures for g in x.gates)


def _sides_from_labels_only(report: FidelityReport) -> bool:
    """A structure has a side and no check of left and right could run, as in a scan of one joint."""
    orientation = [g for g in report.study_gates if g.gate == 2]
    ran = any(g.outcome is not Outcome.NOT_RUN for g in orientation)
    return bool(orientation) and not ran and any(x.side for x in report.structures)


def warnings_of(record: RunRecord, report: FidelityReport) -> list[Coded]:
    """What goes with everything said about this build: how it came about, then sides, then the
    other limits. A run without a 3D model gets none of the warnings about a model's shape."""
    made = bool((record.outcome or {}).get("has_3d_model"))
    found = []
    if record.after_stop:
        found.append(wording.coded("note", "approved_after_stop"))
    if is_preview(report):
        found.append(wording.coded("note", "preview_model"))
    if _sides_from_labels_only(report):
        found.append(wording.coded("note", "sides_from_labels_only"))
    return found + wording.warnings(build_facts(report), made)


def must_say(
    ctx: Context, record: RunRecord, notes: list[Coded], *, said: Iterable[str] = ()
) -> list[Coded]:
    """The notes that this session was not yet told to say about this run.

    Each is asked for once, so that a conversation does not repeat the same notices in every
    answer. ``said`` are the codes that a text of the same result already holds: they count as
    asked for.
    """
    inside = set(said)
    new = [n for n in notes if ctx.session.first_time(f"said/{record.key}/{n.code}")]
    return [n for n in new if n.code not in inside]


def notes_of(ctx: Context, record: RunRecord, warnings: list[Coded]) -> list[Coded]:
    """What kind of study it is, then the warnings."""
    kind = wording.kind_note(kind_of(ctx, record))
    return [*([Coded(code="kind_note", text=kind)] if kind else []), *warnings]


def reasons_of(report: FidelityReport, facts: Facts) -> dict[str, list[Coded]]:
    """The reasons per structure id. The explain stage gives a label of the preview model the
    code of the anatomical rules; here it has its own."""
    found = {x.id: wording.structure_reasons(facts, x) for x in facts.structures}
    if not is_preview(report):
        return found
    kept = [
        x.model_copy(update={"gates": [g for g in x.gates if g.check != PREVIEW_CHECK]})
        for x in report.structures
    ]
    without = build_facts(report.model_copy(update={"structures": kept}))
    preview = wording.coded("note", "preview_model")
    for x, original, plain in zip(
        report.structures, facts.structures, without.structures, strict=True
    ):
        if any(g.check == PREVIEW_CHECK for g in x.gates):
            codes = {r.code for r in original.reasons}
            others = [r for r in wording.structure_reasons(without, plain) if r.code in codes]
            found[plain.id] = [preview, *others]
    return found
