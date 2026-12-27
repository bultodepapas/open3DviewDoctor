"""Pictures: writing a job for the renderer, and reading back what it recorded.

Nothing here opens a picture. The jobs are data for the templates in ``studio/``, which run in
Blender as a separate program. The agent chooses structures, views and a preset; everything else in
a job is filled in here (decision 25).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from trasluz.core.hashing import HashMismatch, sha256_file, verify_sidecar
from trasluz.core.report import FidelityReport
from trasluz.core.structures import State, Tier
from trasluz.explain import build_facts
from trasluz.explain.facts import structure_ids
from trasluz.run import GLB_NAME

from . import schemas as s
from . import wording
from .context import (
    Context,
    has_model,
    kind_of,
    known,
    load_report,
    must_say,
    notes_of,
    reasons_of,
    warnings_of,
)
from .errors import ToolError
from .wording import Coded
from .workspace import RunRecord

#: The studio's check of a job, in this repository.
VALIDATOR = Path(__file__).resolve().parents[3] / "studio" / "validate_job.py"
ORDER_FILE = "order.json"
RENDER_RECORD = "render.json"
#: Whoever runs the renderer puts an empty file of this name beside a job that it gave up.
FAILED_FILE = "failed"
_BLENDER_VERSION = re.compile(r"\d{1,2}(\.\d{1,3}){1,2}")
MAX_RENDER_RECORD_BYTES = 4_000_000


def studio_present() -> bool:
    """The render tools exist only where the check of their jobs does."""
    return VALIDATOR.is_file()


#: Warnings about sides. The first one there is goes with every picture: each prints R and L or
#: shows a side.
_CAVEATS = (*wording.SIDE_LIMITS, "sides_from_labels_only")


def _caveat(warnings: list[Coded]) -> Coded | None:
    """What is not confirmed about sides, as part of the statement about where the camera stands."""
    by_code = {w.code: w for w in warnings}
    return next((by_code[c] for c in _CAVEATS if c in by_code), None)


@dataclass
class _Order:
    """A checked order: every id is known and there is something to draw."""

    record: RunRecord
    report: FidelityReport
    #: Structure id to key, for the structures in the model.
    in_model: dict[str, str]
    hidden: list[str]

    @property
    def hidden_keys(self) -> list[str]:
        # A structure that is not in the model needs no hiding, and the studio refuses its key.
        return [self.in_model[i] for i in self.hidden if i in self.in_model]


def _checked(ctx: Context, args: Any) -> _Order:
    record, report = load_report(ctx, args.report_id)
    ids = structure_ids(report)
    hidden = known(ids, args.hide)
    focus = known(ids, [*getattr(args, "focus", []), *getattr(args, "close", [])])
    if not has_model(ctx, record.key):
        raise ToolError("no_model")
    shown = {
        i: x for i, x in zip(ids, report.structures, strict=True) if x.state != State.NOT_RELIABLE
    }
    if not set(shown) - set(hidden):
        raise ToolError("nothing_to_show")
    if missing := [i for i in focus if i not in shown]:
        raise ToolError("not_in_model", structure_ids=missing)
    if not isinstance(args, (s.RenderViewIn, s.RenderLookIn)) and any(
        x.tier not in (Tier.A, Tier.B) for x in shown.values()
    ):
        raise ToolError("no_reviewed_look")
    if getattr(args, "model", "measured") == "ai_version":
        _ai_version(ctx, record.key)
    return _Order(record, report, {i: x.key for i, x in shown.items()}, hidden)


def makes_pictures(ctx: Context, args: Any) -> bool:
    """A person approves every order. One that cannot succeed fails here, before anyone is asked."""
    _checked(ctx, args)
    return True


def _files(ctx: Context, order: _Order) -> dict[str, Any]:
    """What a version 2 job says about its input."""
    out = ctx.workspace.run_dir(order.record.key) / "out"
    labels = out / "segment" / "labels.nii.gz"
    return {
        "model_sha256": sha256_file(out / GLB_NAME),
        "labels": str(labels) if labels.is_file() else None,
    }


def render_view(ctx: Context, args: s.RenderViewIn) -> s.RenderOut:
    order = _checked(ctx, args)
    views = list(dict.fromkeys(args.views or s.PRESETS[args.preset]))
    return _place(
        ctx,
        order,
        s.StillJob,
        {"views": views},
        drawing_text=wording.own("picture", "still"),
        marks_not_drawn=_unmarked(order, []),
    )


def render_context(ctx: Context, args: s.RenderContextIn) -> s.RenderOut:
    order = _checked(ctx, args)
    focus = list(dict.fromkeys(args.focus))
    fields = {
        **_files(ctx, order),
        "views": list(dict.fromkeys(args.views)),
        "focus": [order.in_model[i] for i in focus],
        "language": args.language,
    }
    return _place(
        ctx,
        order,
        s.ContextJob,
        fields,
        drawing_text=wording.own("picture", "context"),
        focus=focus,
        marks_not_drawn=_unmarked(order, focus),
    )


def _ai_version(ctx: Context, run_key: str) -> tuple[Path, Any]:
    """The current version by an agent, if it changed something and belongs to this very model."""
    from trasluz.modeler.merge import AgentModel  # an optional part
    from trasluz.modeler.versions import AGENT_FOLDER

    out = ctx.workspace.run_dir(run_key) / "out"
    folder = out / AGENT_FOLDER
    try:
        record = AgentModel.load(folder)
    except (HashMismatch, OSError, ValueError):
        raise ToolError("no_ai_version") from None
    if not record.changed or record.measured_model_sha256 != sha256_file(out / GLB_NAME):
        raise ToolError("no_ai_version")
    return folder, record


#: Between the key of a structure and the name of a part that an agent added to it.
_PART_OF = "__"


def model_files(out: Path, folder: Path | None, record: Any) -> dict[str, Any]:
    """What the job of a look or of a comparison says about one model: the measured one of the run
    in ``out``, or the version ``record`` that an agent left in ``folder``."""
    labels = out / "segment" / "labels.nii.gz"
    found: dict[str, Any] = {"labels": str(labels) if labels.is_file() else None}
    if folder is None:
        return found | {"model": str(out / GLB_NAME), "model_sha256": sha256_file(out / GLB_NAME)}
    found |= {"model": str(folder / record.model), "model_sha256": record.model_sha256}
    if record.illustrations is not None:
        more = folder / record.illustrations.file
        found |= {"more": str(more), "more_sha256": record.illustrations.sha256}
    return found


def _with_parts(keys: list[str], record: Any) -> list[str]:
    """The names in the model: an AI version has added parts beside a structure's own surface."""
    added: dict[str, list[str]] = {}
    for structure in record.structures if record else ():
        added[structure.key] = [p.node for p in structure.parts if p.node not in (None, structure.key)]
    return [name for key in keys for name in (key, *added.get(key, []))]


def source_image(out: Path) -> Path | None:
    """The study's own image that the model was made from, as the pipeline stored it."""
    from trasluz.serve.study import VOLUME, study_files

    path = study_files(out).open_path(VOLUME)
    return path if path is not None and path.name.endswith(".nii.gz") else None


#: Taller than wide for one model, the other way round for a row of them.
_LOOK_SIZE = {"layers": (1800, 1200)}


def _around(out: Path, order: _Order, args: s.RenderLookIn) -> list[str]:
    """In an exam of the spine: what is drawn faintly, as in the viewer. Never what was chosen."""
    from trasluz.serve.study import study_files

    if not args.spine_first:
        return []
    chosen = {order.in_model[i] for i in (*args.focus, *args.close)} | set(order.hidden_keys)
    drawn = set(order.in_model.values()) - chosen
    return [key for key in study_files(out).around if key in drawn]


def render_look(ctx: Context, args: s.RenderLookIn) -> s.RenderOut:
    order = _checked(ctx, args)
    out = ctx.workspace.run_dir(order.record.key) / "out"
    folder, record = (
        _ai_version(ctx, order.record.key) if args.model == "ai_version" else (None, None)
    )
    focus, close = list(dict.fromkeys(args.focus)), list(dict.fromkeys(args.close))
    image = source_image(out) if args.look == "cutaway" else None
    width, height = _LOOK_SIZE.get(args.look, (1200, 1600))
    around = _around(out, order, args)
    fields = {
        **model_files(out, folder, record),
        "look": args.look,
        "views": list(dict.fromkeys(args.views)),
        "focus": _with_parts([order.in_model[i] for i in focus], record),
        "close": _with_parts([order.in_model[i] for i in close], record),
        "hide": _with_parts(order.hidden_keys, record),
        "around": _with_parts(around, record),
        "image": str(image) if image else None,
        "width": width, "height": height, "samples": 32,
        "language": args.language,
    }  # fmt: skip
    said = wording.own("look", "cutaway_plain" if args.look == "cutaway" and not image else args.look)
    if around and args.look != "layers":
        missing = args.look in ("apart", "cutaway")
        said = wording.join(said, wording.own("picture", "around_left_out" if missing else "around_faint"))
    if record is not None:
        said = wording.join(said, wording.own("picture", "ai_version"))
    return _place(
        ctx, order, s.LookJob, fields, look=args.look, drawing_text=said, focus=focus or None,
        marks_not_drawn=_unmarked(order, []),
    )  # fmt: skip


def render_turntable(ctx: Context, args: s.RenderTurntableIn) -> s.RenderOut:
    order = _checked(ctx, args)
    fields = {
        **_files(ctx, order),
        "start": args.start,
        "frames": s.TURNS[args.preset],
        "language": args.language,
    }
    return _place(ctx, order, s.TurntableJob, fields)


def _named(order: _Order, wanted: list[str]) -> list[s.NamedStructure]:
    facts = build_facts(order.report)
    reasons = reasons_of(order.report, facts)
    return [
        s.NamedStructure(
            id=x.id,
            name=wording.structure_name(facts, x),
            state=wording.state(x.state),
            reasons=reasons[x.id],
        )
        for x in facts.structures
        if x.id in wanted
    ]


def _unmarked(order: _Order, focus: list[str]) -> list[s.NamedStructure]:
    """The structures drawn without a mark for their state or for the edge of the scan."""
    ids = structure_ids(order.report)
    wanted = [
        i
        for i, x in zip(ids, order.report.structures, strict=True)
        if i in order.in_model
        and i not in focus
        and i not in order.hidden
        and (x.state != State.CONSISTENT or x.touches_scan_edge)
    ]
    return _named(order, wanted)


def _place(
    ctx: Context, order: _Order, form: type[Any], fields: dict[str, Any], **said: Any
) -> s.RenderOut:
    """Check the job with the studio's own program, write it down and say what was ordered."""
    model = ctx.workspace.run_dir(order.record.key) / "out" / GLB_NAME
    verify_sidecar(model)
    job_id = ctx.session.issue("jb", f"{order.record.key}/{os.urandom(8).hex()}")
    folder = ctx.workspace.run_dir(order.record.key) / "jobs" / job_id
    whole = {"model": str(model), "hide": order.hidden_keys, **fields}
    job = form(out_dir=str(folder / "renders"), **whole)
    folder.mkdir(parents=True)
    path = folder / "job.json"
    path.write_text(job.model_dump_json(indent=2, exclude_none=True) + "\n", encoding="utf-8")
    frames = getattr(job, "frames", None) or len(job.views)
    try:
        accept(path)
        if not ctx.session.spend("frames", ctx.policy.max_frames, frames):
            left = ctx.policy.max_frames - ctx.session.spent("frames")
            raise ToolError("frame_budget_exhausted", left=left)
    except Exception:
        shutil.rmtree(folder)
        raise
    warnings = warnings_of(order.record, order.report)
    caveat, kind = _caveat(warnings), kind_of(ctx, order.record)
    around = "_object" if kind == "synthetic" else ""  # a test object is not a patient

    def picture(name: str, view: s.View | None, camera: wording.Text) -> s.Picture:
        return s.Picture(
            image_id=ctx.session.issue("im", f"{job_id}/{name}"),
            view=view,
            view_text=wording.own("view", view) if view else None,
            camera=wording.join(camera, caveat.text) if caveat else camera,
        )

    if isinstance(job, s.TurntableJob):
        made = [picture("turntable", None, wording.own(f"camera_turn{around}", job.start))]
    else:
        made = [picture(v, v, wording.own(f"camera{around}", v)) for v in job.views]
    out = s.RenderOut(
        job_id=job_id,
        status="queued",
        status_text=_status_text(ctx, "queued", job.template),
        warnings=warnings,
        drawing=job.template,
        pictures=made,
        hidden=_named(order, order.hidden),
        kind_note=wording.kind_note(kind),
        **said,
    )
    out = wording.fit(out, kind, True)
    # A job has no field for a warning and its template refuses unknown ones, so the caveats and
    # the ids are kept beside it, for whoever runs the renderer and for render_status.
    text = out.model_dump_json(indent=2, exclude_none=True)
    (folder / ORDER_FILE).write_text(text + "\n", encoding="utf-8")
    if ctx.renderer is not None:
        try:
            ctx.renderer(path)
        except Exception as error:  # noqa: BLE001 - the agent gets a code, the operator the error
            ctx.workspace.log_error("render", error)
            (folder / FAILED_FILE).touch()
    recorded = _recorded(folder, structure_ids(order.report), out)
    out.must_say = _due(ctx, order.record, out)
    return _with_status(ctx, out, recorded)


def _due(ctx: Context, record: RunRecord, out: s.RenderOut) -> list[Coded]:
    """The notes to say, without the caveat that is part of every 'camera' of this result."""
    caveat = _caveat(out.warnings)
    notes = notes_of(ctx, record, out.warnings)
    return must_say(ctx, record, notes, said=(caveat.code,) if caveat else ())


def accept(path: Path) -> None:
    """The studio's own check of a job.

    Run as a separate program: the studio is GPL-3.0-or-later and never shares a process with this
    package (studio/README.md, decisions 18 and 25).
    """
    command = [sys.executable, "-I", str(VALIDATOR), str(path), "--files"]
    done = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
    if done.returncode != 0:
        raise JobRefused(done.stderr[:2000])


class JobRefused(RuntimeError):
    """The studio's check refused a job. Its words are for the operator."""


def render_status(ctx: Context, args: s.RenderStatusIn) -> s.RenderStatusOut:
    run_key = ctx.session.resolve("jb", args.job_id).partition("/")[0]
    record = ctx.workspace.run(run_key)
    folder = ctx.workspace.run_dir(run_key) / "jobs" / args.job_id
    if record is None or not (folder / ORDER_FILE).is_file():
        raise ToolError("unknown_id", id=args.job_id)
    ctx.workspace.study(record.study)
    order = s.RenderOut.model_validate_json((folder / ORDER_FILE).read_text(encoding="utf-8"))
    recorded = _recorded(folder, structure_ids(ctx.workspace.report(run_key)), order)
    out = s.RenderStatusOut(**order.model_dump())
    out.must_say = _due(ctx, record, order)
    return _with_status(ctx, out, recorded)


def _status_text(ctx: Context, status: str, drawing: s.Drawing) -> wording.Text:
    if status == "queued" and ctx.rendered_by == "service":
        status = "queued_by_service"
    return wording.own("video" if drawing == "turntable" else "picture", status)


def _with_status(ctx: Context, out: s.RenderOut, recorded: dict[str, Any]) -> Any:
    fields = {k: v for k, v in recorded.items() if k in type(out).model_fields}
    text = _status_text(ctx, recorded["status"], out.drawing)
    return out.model_copy(update={**fields, "status_text": text})


def _failed(code: str) -> dict[str, Any]:
    return {"status": "render_failed", "reason": wording.coded("render_reason", code)}


def _recorded(folder: Path, ids: dict[str, str], order: s.RenderOut) -> dict[str, Any]:
    """What the renderer wrote down, checked against the order. Its own words are not repeated."""
    path = folder / "renders" / RENDER_RECORD
    if (folder / FAILED_FILE).exists():
        return _failed("renderer_error")
    if not path.is_file():
        # Pictures without a record are not usable: the renderer is at work, or it stopped.
        return {"status": "queued"}
    try:
        if path.stat().st_size > MAX_RENDER_RECORD_BYTES:
            raise ValueError("the record is too large")
        record = json.loads(path.read_text(encoding="utf-8"))
        job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
        shown = _drawn(record, job, path.parent, ids, order)
        version = str(record.get("blender", ""))
        if record["geometry"]["unchanged"] is not True:
            raise ValueError("the record does not say that the geometry is unchanged")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return _failed("record_mismatch")
    return {
        "status": "rendered",
        "structures_shown": shown,
        "geometry": wording.coded("picture", "geometry_unchanged"),
        "renderer_version": version if _BLENDER_VERSION.fullmatch(version) else None,
    }


def _drawn(
    record: dict[str, Any],
    job: dict[str, Any],
    renders: Path,
    ids: dict[str, str],
    order: s.RenderOut,
) -> list[str]:
    """The ids of the structures drawn. Raises if the record is not about this order."""
    if any(record[k] != job[k] for k in ("template", "version")):
        raise ValueError("the record is of another template")
    if "look" in job and record["look"] != job["look"]:
        raise ValueError("the record is of another look")
    if job["version"] == 1:
        made, keys = set(record["views"]), record["structures_shown"]
    else:
        if record["model_sha256"] != job["model_sha256"]:
            raise ValueError("the record is of another model")
        drawn = {x["key"]: x["role"] for x in record["structures"]}
        made, keys = {p["file"] for p in record["pictures"]}, list(drawn)
        if set(job.get("focus", ())) != {k for k, role in drawn.items() if role == "focus"}:
            raise ValueError("other structures are in focus")
    if job["template"] == "turntable":
        wanted = {f"frame-{n:04d}.png" for n in range(job["frames"])}
        if not (renders / "turntable.mp4").is_file():
            raise ValueError("there is no video")
    else:
        wanted = {f"{view}.png" for view in job["views"]}
    if wanted - made or not all((renders / name).is_file() for name in wanted):
        raise ValueError("a picture is missing")
    # A key that this report does not have raises KeyError: then the record is not trusted.
    by_key = {key: i for i, key in ids.items()}
    shown = list(dict.fromkeys(by_key[key.partition(_PART_OF)[0]] for key in keys))
    if set(shown) & {x.id for x in order.hidden} or not shown:
        raise ValueError("other structures were drawn")
    return shown
