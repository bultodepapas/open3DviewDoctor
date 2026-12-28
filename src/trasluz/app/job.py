"""The worker process: one study from its files to its pictures, the pictures ordered in a chat, or
the description of a study that was built before there were descriptions.

    python -m trasluz.app.job build RUN_DIR [--task total|total_mr]
    python -m trasluz.app.job orders RUN_DIR
    python -m trasluz.app.job describe RUN_DIR

RUN_DIR is the folder of one run of a study (store.py), a workspace of ``trasluz.tools``.

A process of its own, so that whatever goes wrong in it ends it and not the service. It speaks
through files: ``job/progress.json`` says what it is doing, ``job/outcome.json`` how it ended, and
``job/about.json`` what the files say the study is.
The study is built through ``trasluz.tools``, the same way an assistant would, so that the check
of every picture order and the wording of every result exist once.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import time
from functools import partial
from pathlib import Path
from typing import Any

from trasluz.core.recipe import DEFAULT_STUDIO, STANDARD, Reconstruction, Studio
from trasluz.core.run_folder import not_the_spine
from trasluz.ingest import IngestError, describe_study, ingest_study
from trasluz.tools import Policy, Registry, Workspace, pictures
from trasluz.tools.context import pipeline_runner

from . import blender
from .files import read_json, take, write_private

JOB_FOLDER = "job"
PROGRESS = "progress.json"
OUTCOME = "outcome.json"
ABOUT = "about.json"
#: Under which session of the tool layer the service's own orders are kept.
SESSION = "service"
#: Folder of a study with the pictures of two of its results side by side, see pairs.py.
PAIRS = "pairs"
_MANY = 1_000_000


def standard_orders(
    report_id: str, *, with_image: bool, spine: bool = False
) -> list[tuple[str, dict[str, Any]]]:
    """The pictures every model gets: the model as in an atlas and, if the images it was made from
    can be put on the cut, cut open. Others, and the plain ones, are ordered on the page. ``spine``:
    an exam of the spine, which is also shown from behind."""
    wanted = [("atlas", ["left", "posterior"] if spine else ["left"])]
    if with_image:
        wanted.append(("cutaway", ["left"]))
    return [("render_look", {"report_id": report_id, "look": k, "views": v}) for k, v in wanted]


def service_registry(workspace: Workspace, **options: Any) -> Registry:
    """The tools as the service uses them. The person who uploaded a study asked for its model and
    its pictures, so nobody is asked again. An assistant never gets this registry."""
    kinds = tuple({e.data_class for e in workspace.config.studies})
    policy = Policy(
        data_level="L1",
        data_classes=kinds,
        preapproved=("build_model", "render_view", "render_context", "render_look", "render_turntable"),
        max_calls=_MANY,
        max_frames=_MANY,
    )
    return Registry(workspace, caller="trasluz-app", policy=policy, **options)


class _Said:
    """Writes the two files."""

    def __init__(self, study: Path):
        self.folder = study / JOB_FOLDER
        self.outcome: dict[str, Any] = {"seconds": {}}

    def step(self, name: str) -> None:
        write_private(self.folder / PROGRESS, json.dumps({"step": name}) + "\n")

    def add(self, **facts: Any) -> None:
        self.outcome |= facts
        write_private(self.folder / OUTCOME, json.dumps(self.outcome, ensure_ascii=False) + "\n")

    def timed(self, name: str, started: float) -> None:
        self.add(seconds={**self.outcome["seconds"], name: round(time.perf_counter() - started, 1)})


def describe(study: Path) -> None:
    """Before the build, so that the list can say what is being built. It is kept in the job's own
    folder, because it holds a date and an assistant reads facts from the workspace."""
    workspace = Workspace(study)
    try:
        about = describe_study(workspace.path(workspace.config.studies[0].source)).model_dump()
    except Exception as error:  # noqa: BLE001 - a study without a description can still be built
        workspace.log_error("about", error)
        about = {}
    write_private(study / JOB_FOLDER / ABOUT, json.dumps(about) + "\n")


def _top(study: Path) -> Path:
    """The folder of the study that this run is of, as in store.py."""
    return study.parent.parent if study.parent.name == "runs" else study


def earlier_outputs(study: Path) -> tuple[Path, ...]:
    """What the other runs of the same study left, the newest run first. A run that was deleted has
    moved out of these places."""
    top = _top(study)
    numbered = [p for p in top.glob("runs/[0-9]*") if p.name.isdecimal()]
    runs = sorted(numbered, key=lambda p: int(p.name), reverse=True)
    return tuple(
        out for run in (*runs, top) if run != study for out in sorted(run.glob("private/runs/*/out"))
    )


def build(
    study: Path,
    task: str | None,
    reconstruction: Reconstruction = STANDARD,
    studio: Studio = DEFAULT_STUDIO,
) -> None:
    said = _Said(study)
    said.step("build")
    describe(study)
    workspace = Workspace(study)
    registry = service_registry(
        workspace,
        session=workspace.session(SESSION),
        renderer=blender.render,
        runner=partial(pipeline_runner, reconstruction=reconstruction),
        earlier_runs=earlier_outputs(study),
    )
    listed = registry.call("list_studies")
    study_id = listed["result"]["studies"][0]["study_id"]
    started = time.perf_counter()
    answer = registry.call(
        "build_model", {"study_id": study_id, **({"task": task} if task else {})}
    )
    said.timed("build", started)
    if not answer["ok"]:
        return _no_result(said, workspace, answer["error"]["code"])
    result = answer["result"]
    if result["status"] not in ("complete", "stopped", "refused"):
        return said.add(state="failed", error={"kind": "internal_error"})
    report_id = result.get("report_id")
    run = registry.session.resolve("rp", report_id) if report_id else _latest_run(workspace)
    # An id of this session means nothing to anybody else, and a new run after a stop is asked for
    # on the page.
    ids = ("report_id", "earlier_report_id", "new_run_approval_id", "must_say")
    kept = {k: v for k, v in result.items() if k not in ids}
    said.add(state=result["status"], result=kept, run=run)
    if result["status"] == "refused" and run is None:
        _keep_images(workspace, study)
    if result["status"] == "complete" and result["has_3d_model"]:
        _make_pictures(said, registry, report_id, studio)
    return None


def _latest_run(workspace: Workspace) -> str | None:
    runs = [r for key in workspace.studies() for r in workspace.runs(key)]
    return runs[0].key if runs else None


def _no_result(said: _Said, workspace: Workspace, code: str) -> None:
    if code == "study_unreadable":  # a property of the input, not a fault of the program
        return said.add(state="refused", error={"kind": code})
    error = {"kind": code}
    run = _latest_run(workspace)
    # The pipeline records the kind of error only, because its text may quote a header.
    record = read_json(workspace.run_dir(run) / "out" / "run.json") if run else None
    if record and record.get("status") == "error":
        error["detail"] = str(record.get("reason", ""))[:80]
    return said.add(state="failed", error=error)


def _keep_images(workspace: Workspace, study: Path) -> None:
    """A study refused before the pipeline ran still shows its images, if they can be read."""
    entry = workspace.config.studies[0]
    try:
        ingest_study(workspace.path(entry.source), study / "images" / "ingest")
    except (IngestError, OSError) as error:
        workspace.log_error("images", error)


def _make_pictures(
    said: _Said, registry: Registry, report_id: str, studio: Studio = DEFAULT_STUDIO
) -> None:
    if not pictures.studio_present() or blender.find_blender() is None:
        return said.add(pictures={"state": "skipped", "reason": "no_blender"})
    said.add(pictures={"state": "running"})
    said.step("pictures")
    failed = 0
    run = registry.session.resolve("rp", report_id)
    out = registry.workspace.run_dir(run) / "out"
    image, spine = pictures.source_image(out), bool(not_the_spine(out))
    orders = standard_orders(report_id, with_image=image is not None, spine=spine)
    if studio.looks:
        orders = [
            ("render_look", {"report_id": report_id, "look": look, "views": list(studio.views)})
            for look in studio.looks
        ]
    for tool, arguments in orders:
        started = time.perf_counter()
        answer = registry.call(tool, arguments)
        said.timed(f"{tool} {arguments['look']}", started)
        if not answer["ok"] or answer["result"]["status"] != "rendered":
            failed += 1
    if not failed:
        return said.add(pictures={"state": "made"})
    state = "partly" if failed < len(orders) else "failed"
    return said.add(pictures={"state": state, "reason": "renderer_error"})


def open_orders(study: Path) -> list[Path]:
    """Jobs written by the tool layer, and pictures of two results (pairs.py), that no renderer has
    finished or given up."""
    jobs = [
        *(j for j in study.glob("private/runs/*/jobs/*/job.json") if (j.parent / pictures.ORDER_FILE).is_file()),
        *_top(study).glob(f"{PAIRS}/*/job.json"),
    ]  # fmt: skip
    jobs.sort(key=lambda p: p.stat().st_mtime)
    return [
        job
        for job in jobs
        if not (job.parent / "renders" / pictures.RENDER_RECORD).is_file()
        and not (job.parent / pictures.FAILED_FILE).exists()
    ]


def orders(study: Path) -> None:
    said = _Said(study)
    said.step("orders")
    workspace = Workspace(study)
    for job in open_orders(study):
        started = time.perf_counter()
        try:
            blender.render(job)
        except Exception as error:  # noqa: BLE001 - the next order may still work
            workspace.log_error("render", error)
            (job.parent / pictures.FAILED_FILE).touch()
        said.timed(job.parent.name, started)
    said.add(state="done")


def _end_with(parent: int) -> None:
    """Ends this process and its children when the service is gone, also if it was killed."""

    def watch() -> None:
        while os.getppid() == parent:
            time.sleep(1)
        os.killpg(os.getpgrp(), signal.SIGTERM)

    threading.Thread(target=watch, daemon=True).start()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m trasluz.app.job")
    parser.add_argument("what", choices=("build", "orders", "describe"))
    parser.add_argument("study", type=Path)
    parser.add_argument("--task", choices=("total", "total_mr"))
    parser.add_argument(
        "--reconstruction", type=Reconstruction.model_validate_json, default=STANDARD
    )
    parser.add_argument("--studio", type=Studio.model_validate_json, default=DEFAULT_STUDIO)
    args = parser.parse_args(argv)
    os.umask(0o077)
    if os.getpgrp() == os.getpid():  # started by the service, in a group of its own
        _end_with(os.getppid())
    with take(args.study / JOB_FOLDER / ".lock"):
        if args.what == "build":
            build(args.study, args.task, args.reconstruction, args.studio)
        elif args.what == "orders":
            orders(args.study)
        else:
            describe(args.study)
    return 0


if __name__ == "__main__":
    sys.exit(main())
