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

from trasluz.core.hashing import sha256_file, verify_sidecar
from trasluz.core.report import FidelityReport
from trasluz.core.structures import State, Tier
from trasluz.explain.facts import structure_ids
from trasluz.run import GLB_NAME

from . import schemas as s
from . import wording
from .context import Context, has_model, kind_of, known, load_report, warnings_of
from .errors import ToolError
from .wording import Coded
from .workspace import RunRecord

#: The studio's check of a job, in this repository.
VALIDATOR = Path(__file__).resolve().parents[3] / "studio" / "validate_job.py"
ORDER_FILE = "order.json"
RENDER_RECORD = "render.json"
_FAILED = "failed"
_BLENDER_VERSION = re.compile(r"\d{1,2}(\.\d{1,3}){1,2}")
MAX_RENDER_RECORD_BYTES = 4_000_000


def studio_present() -> bool:
    """The render tools exist only where the check of their jobs does."""
    return VALIDATOR.is_file()


def _caveat(text: wording.Text, warnings: list[Coded]) -> wording.Text:
    """What is not confirmed about sides, as part of the statement about where the camera stands."""
    return wording.join(text, *(w.text for w in warnings if w.code in wording.SIDE_LIMITS))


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
    hidden, focus = known(ids, args.hide), known(ids, getattr(args, "focus", []))
    if not has_model(ctx, record.key):
        raise ToolError("no_model")
    shown = {
        i: x for i, x in zip(ids, report.structures, strict=True) if x.state != State.NOT_RELIABLE
    }
    if not set(shown) - set(hidden):
        raise ToolError("nothing_to_show")
    if missing := [i for i in focus if i not in shown]:
        raise ToolError("not_in_model", structure_ids=missing)
    if not isinstance(args, s.RenderViewIn) and any(
        x.tier not in (Tier.A, Tier.B) for x in shown.values()
    ):
        raise ToolError("no_reviewed_look")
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
    return _place(ctx, order, s.StillJob, {"views": views})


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


def render_turntable(ctx: Context, args: s.RenderTurntableIn) -> s.RenderOut:
    order = _checked(ctx, args)
    fields = {
        **_files(ctx, order),
        "start": args.start,
        "frames": s.TURNS[args.preset],
        "language": args.language,
    }
    return _place(ctx, order, s.TurntableJob, fields)


def _unmarked(order: _Order, focus: list[str]) -> list[str]:
    """The faint structures whose state, or edge of the scan, the picture does not mark."""
    ids = structure_ids(order.report)
    return [
        i
        for i, x in zip(ids, order.report.structures, strict=True)
        if i in order.in_model
        and i not in focus
        and i not in order.hidden
        and (x.state != State.CONSISTENT or x.touches_scan_edge)
    ]


def _place(
    ctx: Context, order: _Order, form: type[Any], fields: dict[str, Any], **said: Any
) -> s.RenderOut:
    """Check the job with the studio's own program, write it down and say what was ordered."""
    model = ctx.workspace.run_dir(order.record.key) / "out" / GLB_NAME
    verify_sidecar(model)
    job_id = ctx.session.issue("jb", f"{order.record.key}/{os.urandom(8).hex()}")
    folder = ctx.workspace.run_dir(order.record.key) / "jobs" / job_id
    job = form(model=str(model), out_dir=str(folder / "renders"), hide=order.hidden_keys, **fields)
    folder.mkdir(parents=True)
    path = folder / "job.json"
    path.write_text(job.model_dump_json(indent=2, exclude_none=True) + "\n", encoding="utf-8")
    frames = getattr(job, "frames", None) or len(job.views)
    try:
        _accept(path)
        if not ctx.session.spend("frames", ctx.policy.max_frames, frames):
            left = ctx.policy.max_frames - ctx.session.spent("frames")
            raise ToolError("frame_budget_exhausted", left=left)
    except Exception:
        shutil.rmtree(folder)
        raise
    warnings = warnings_of(order.record, order.report)

    def picture(name: str, view: s.View | None, camera: wording.Text) -> s.Picture:
        return s.Picture(
            image_id=ctx.session.issue("im", f"{job_id}/{name}"), view=view, camera=camera
        )

    if isinstance(job, s.TurntableJob):
        camera = _caveat(wording.own("camera_turn", job.start), warnings)
        made = [picture("turntable", None, camera)]
    else:
        made = []
        for view in job.views:
            camera = wording.own("camera", view)
            sided = view in ("left", "right")
            made.append(picture(view, view, _caveat(camera, warnings) if sided else camera))
    out = s.RenderOut(
        job_id=job_id,
        status="queued",
        status_text=wording.own("picture", "queued"),
        warnings=warnings,
        drawing=job.template,
        pictures=made,
        hidden=order.hidden,
        kind_note=wording.kind_note(kind_of(ctx, order.record)),
        **said,
    )
    # A job has no field for a warning and its template refuses unknown ones, so the caveats and
    # the ids are kept beside it, for whoever runs the renderer and for render_status.
    text = out.model_dump_json(indent=2, exclude_none=True)
    (folder / ORDER_FILE).write_text(text + "\n", encoding="utf-8")
    if ctx.renderer is not None:
        try:
            ctx.renderer(path)
        except Exception as error:  # noqa: BLE001 - the agent gets a code, the operator the error
            ctx.workspace.log_error("render", error)
            (folder / _FAILED).touch()
    recorded = _recorded(folder, structure_ids(order.report), out)
    return _with_status(out, recorded)


def _accept(path: Path) -> None:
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
    return _with_status(s.RenderStatusOut(**order.model_dump()), recorded)


def _with_status(out: s.RenderOut, recorded: dict[str, Any]) -> Any:
    fields = {k: v for k, v in recorded.items() if k in type(out).model_fields}
    text = wording.own("picture", recorded["status"])
    return out.model_copy(update={**fields, "status_text": text})


def _failed(code: str) -> dict[str, Any]:
    return {"status": "render_failed", "reason": wording.coded("render_reason", code)}


def _recorded(folder: Path, ids: dict[str, str], order: s.RenderOut) -> dict[str, Any]:
    """What the renderer wrote down, checked against the order. Its own words are not repeated."""
    path = folder / "renders" / RENDER_RECORD
    if (folder / _FAILED).exists():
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
    shown = [by_key[key] for key in keys]
    if set(shown) & set(order.hidden) or not shown:
        raise ValueError("other structures were drawn")
    return shown
