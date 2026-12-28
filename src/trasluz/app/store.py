"""The studies of this installation, one folder and one record each. The records are the queue.

    DIR/studies/<id>/study.json      the study and its runs; written by the service only
    DIR/studies/<id>/upload/         the files as received, under generated names
    DIR/studies/<id>/workspace.json  and private/, images/, job/: the first run
    DIR/studies/<id>/runs/<n>/       the same four for each later run, from 2 on
    DIR/studies/<id>/remarks.json    what people wrote about the runs (remarks.py)
    DIR/patients.json                the patients a professional sorts them by (patients.py)

A study is processed as often as a person wants. Every run has a workspace of ``trasluz.tools`` of
its own, so a new one takes nothing from an earlier one, and an assistant that is asked about one
run cannot list or open another. The first run lies where the only one lay before there were
several; a record from then is read as a study with one run.
"""

from __future__ import annotations

import re
import secrets
import shutil
import threading
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from trasluz.core.recipe import Recipe
from trasluz.tools import Policy, StudyEntry, Workspace, WorkspaceConfig
from trasluz.tools.admin import save_config
from trasluz.tools.workspace import CONFIG

from .files import now, private_folder, read_json, write_private
from .job import JOB_FOLDER, OUTCOME
from .recipes import RECOMMENDED

State = Literal[
    "uploading", "queued", "running", "complete", "stopped", "refused", "failed", "cancelled"
]
#: The states in which nothing more happens by itself.
ENDED: tuple[State, ...] = ("complete", "stopped", "refused", "failed", "cancelled")
Kind = Literal["personal", "public", "synthetic"]
Scan = Literal["CT", "MR"]
#: What a person said about a file that does not state its kind of scan, as a segmentation task.
TASKS: dict[str, str] = {"CT": "total", "MR": "total_mr"}

#: What the chat offers a language model. The service builds, and a second run is a person's
#: decision, made on the page. A tool that is added to the layer later is not offered by itself.
CHAT_TOOLS = (
    "list_studies",
    "list_series",
    "get_report",
    "get_report_text",
    "describe_structure",
    "render_view",
    "render_context",
    "render_look",
    "render_turntable",
    "render_status",
    "explain_request",
    "explain_submit",
    "get_skills",
)

#: Added while a person lets the agent work on the model of this study (decision 30).
MODEL_TOOLS = (
    "model_open",
    "model_operations",
    "model_apply",
    "model_script",
    "model_verify",
    "model_undo",
    "model_submit",
    "model_status",
    "model_look",  # the model's outline over a slice; scan pixels only with a consent of their own
)
#: All that the second agent gets, in a session of its own.
AUDIT_TOOLS = ("audit_get", "audit_decide", "audit_look")

_ID = re.compile(r"[0-9a-f]{16}")
RECORD = "study.json"
RUNS = "runs"
#: What a run leaves in its folder, besides the workspace's configuration.
_LEFT = ("private", "images", JOB_FOLDER)
_DELETED = ".deleted-"


class _OfStudy(BaseModel):
    """What holds for a study however often it is processed."""

    model_config = ConfigDict(extra="ignore")

    id: str
    number: int = Field(description="For people, in the order of arrival.")
    kind: Kind
    scan: Scan | None = Field(default=None, description="As stated by the person, for NIfTI only.")
    created: str
    files: int = 0
    bytes: int = 0
    consents: list[str] = Field(
        default_factory=list,
        description="Who may receive facts about this study, as a person allowed each of them.",
    )
    about: dict[str, Any] | None = Field(
        default=None,
        description="Read from the headers (trasluz.ingest.about), {} if that failed. For the "
        "page only: it holds a date, so it is not in the workspace.",
    )
    # A person's own words. They are shown to that person and go nowhere else: not into the audit
    # log, not into the workspace of the tool layer, not to a provider.
    name: str | None = None
    note: str | None = None
    tags: list[str] = Field(default_factory=list)
    patient: str | None = Field(default=None, description="Id of a patient. None: not sorted yet.")


class _OfRun(BaseModel):
    """One time that a study was processed, and what came of it."""

    model_config = ConfigDict(extra="ignore")

    recipe: Recipe | None = None  # unknown for runs made before selectable recipes
    run_number: int = Field(default=1, description="From 1. A number is never used again.")
    state: State = "uploading"
    queued: str | None = None
    started: str | None = None
    finished: str | None = None
    run: str | None = Field(default=None, description="Name of the run folder with the result.")
    result: dict[str, Any] | None = Field(default=None, description="Of the tool build_model.")
    error: dict[str, str] | None = Field(default=None, description="'kind' and maybe 'detail'.")
    pictures: dict[str, str] | None = Field(default=None, description="'state' and maybe 'reason'.")
    orders: bool = Field(default=False, description="Pictures ordered in the chat are waiting.")
    modelling: bool = Field(
        default=False, description="A person lets the agent work on copies of this model."
    )
    audit: dict[str, str] | None = Field(
        default=None, description="Of the second agent: 'state' (running, done, failed), 'reason'."
    )


class _Record(_OfStudy):
    """What ``study.json`` holds."""

    runs: list[_OfRun] = Field(min_length=1, description="Oldest first.")
    last_run: int = Field(default=1, description="The highest number given so far.")
    shown: int | None = Field(
        default=None, description="The run a person chose to look at. None: the newest complete."
    )
    deleted: list[int] = Field(
        default_factory=list,
        description="Runs that a person deleted. Only their folders may be removed: a folder with "
        "a result that is in neither list is a sign of a record that was put back.",
    )

    @model_validator(mode="before")
    @classmethod
    def _from_before_runs(cls, data: Any) -> Any:
        if not isinstance(data, dict) or "runs" in data:
            return data
        first = {k: v for k, v in data.items() if k in _OfRun.model_fields}
        consent = data.get("consent")
        return {**data, "runs": [first], "consents": [consent] if consent else []}

    def pick(self, number: int | None) -> _OfRun:
        """A run by its number; without one the run that is shown."""
        if number is None:
            number = self.shown_number
        for run in self.runs:
            if run.run_number == number:
                return run
        raise UnknownStudy(f"{self.id}/{number}")

    @property
    def shown_number(self) -> int:
        numbers = [r.run_number for r in self.runs]
        if self.shown in numbers:
            return self.shown
        complete = [r.run_number for r in self.runs if r.state == "complete"]
        return (complete or numbers)[-1]


class Study(_OfStudy, _OfRun):
    """A study with one of its runs, as everything outside this module sees it."""

    @property
    def key(self) -> tuple[str, int]:
        return self.id, self.run_number


class UnknownStudy(KeyError):
    pass


class WrongState(RuntimeError):
    """The study is not in a state in which this can be done."""


def has_result(folder: Path) -> bool:
    """Whether the folder of a run holds something that a pipeline made."""
    return any(folder.glob("private/runs/*/out/*"))


class Store:
    """Where a method takes ``run``, that is the number of a run; None is the one that is shown."""

    def __init__(self, root: Path):
        self.root = private_folder(root)
        self.lock = threading.RLock()
        self._studies: dict[str, _Record] = {}
        for path in sorted(self.root.glob(f"*/{RECORD}")):
            record = read_json(path)
            if record is not None and _ID.fullmatch(path.parent.name):
                self._studies[path.parent.name] = _Record.model_validate(record)

    # -- folders ------------------------------------------------------------------

    def folder(self, study_id: str) -> Path:
        """Of a known study. The id is looked up, so no path can be built from a request."""
        self._record(study_id)
        return self.root / study_id

    def run_folder(self, study_id: str, run: int | None = None) -> Path:
        number = self.get(study_id, run).run_number
        folder = self.root / study_id
        return folder if number == 1 else folder / RUNS / str(number)

    def run_bytes(self, study_id: str, run: int | None = None) -> int:
        """What a run takes on the disk. The uploaded files belong to all runs and do not count."""
        folder = self.run_folder(study_id, run)
        files = (p for name in _LEFT for p in (folder / name).rglob("*"))
        return sum(p.lstat().st_size for p in files if p.is_file())

    def deleted_runs(self, study_id: str) -> list[int]:
        return self._record(study_id).deleted

    def unlisted_runs(self, study_id: str) -> list[int]:
        """Folders with a result that the record does not name and that nobody deleted. They are
        kept; a person has to look."""
        record, top = self._record(study_id), self.root / study_id
        known = {*(r.run_number for r in record.runs), *record.deleted}
        found = {1: top, **{int(p.name): p for p in _numbered(top / RUNS)}}
        return sorted(n for n, folder in found.items() if n not in known and has_result(folder))

    # -- records --------------------------------------------------------------------

    def _record(self, study_id: str) -> _Record:
        with self.lock:
            found = self._studies.get(study_id)
            if found is None:
                raise UnknownStudy(study_id)
            return found

    def all(self) -> list[Study]:
        """Every study with the run that is shown, the last one first."""
        with self.lock:
            records = sorted(self._studies.values(), key=lambda s: s.number, reverse=True)
            return [_seen(r, r.pick(None)) for r in records]

    def all_runs(self) -> list[Study]:
        with self.lock:
            return [_seen(r, run) for r in self._studies.values() for run in r.runs]

    def runs(self, study_id: str) -> list[Study]:
        """Of one study, the newest first."""
        record = self._record(study_id)
        return [_seen(record, run) for run in reversed(record.runs)]

    def get(self, study_id: str, run: int | None = None) -> Study:
        record = self._record(study_id)
        return _seen(record, record.pick(run))

    def shown(self, study_id: str) -> int:
        return self._record(study_id).shown_number

    def create(
        self,
        kind: Kind,
        scan: Scan | None = None,
        *,
        recipe: Recipe = RECOMMENDED,
        **own: str | list[str] | None,
    ) -> Study:
        """``own``: ``name``, ``note``, ``tags`` and ``patient``, as the person gave them."""
        with self.lock:
            number = 1 + max((s.number for s in self._studies.values()), default=0)
            record = _Record(
                id=secrets.token_hex(8),
                number=number,
                kind=kind,
                scan=scan,
                created=now(),
                runs=[_OfRun(recipe=recipe)],
                **own,
            )
            private_folder(self.root / record.id / "upload")
            self._save(record)
            return self.get(record.id)

    def update(
        self,
        study_id: str,
        run: int | None = None,
        /,  # ``run`` is also the name of a field: the folder of the result
        *,
        only: tuple[State, ...] | None = None,
        **fields: Any,
    ) -> Study:
        """Changes a record. ``only``: refuse unless the run is in one of these states."""
        with self.lock:
            record = self._record(study_id)
            before = record.pick(run)
            if only is not None and before.state not in only:
                raise WrongState(before.state)
            of_run = {k: v for k, v in fields.items() if k in _OfRun.model_fields}
            of_study = {k: v for k, v in fields.items() if k not in of_run}
            after = before.model_copy(update=of_run)
            runs = [after if r is before else r for r in record.runs]
            self._save(record.model_copy(update={**of_study, "runs": runs}))
            return self.get(study_id, after.run_number)

    def _save(self, record: _Record) -> None:
        write_private(self.root / record.id / RECORD, record.model_dump_json(indent=1) + "\n")
        self._studies[record.id] = record

    # -- runs -----------------------------------------------------------------------------

    def add_run(self, study_id: str, *, recipe: Recipe = RECOMMENDED) -> Study:
        """Queues the study once more. What the runs before it made stays as it is, and the new
        run is shown as soon as it is complete."""
        with self.lock:
            record = self._record(study_id)
            if any(r.state not in ENDED for r in record.runs):
                raise WrongState("running")
            number = record.last_run + 1
            top = self.root / study_id
            while has_result(folder := top / RUNS / str(number)):  # of a run the record forgot
                number += 1
            shutil.rmtree(folder, ignore_errors=True)  # of a service that ended right here
            private_folder(top / RUNS)
            private_folder(folder)
            config = WorkspaceConfig.model_validate_json((top / CONFIG).read_text(encoding="utf-8"))
            (entry,) = config.studies
            paths = {k: getattr(entry, k) for k in ("source", "labels", "table")}
            up = {k: f"../../{path}" for k, path in paths.items() if path}
            self._write_workspace(folder, record.kind, entry.model_copy(update=up))
            run = _OfRun(recipe=recipe, run_number=number, state="queued", queued=now())
            more = {"runs": [*record.runs, run], "last_run": number, "shown": None}
            self._save(record.model_copy(update=more))
            return self.get(study_id, number)

    def show(self, study_id: str, run: int | None) -> Study:
        """A person's choice of the run to look at. None: always the newest complete one."""
        with self.lock:
            record = self._record(study_id)
            if run is not None:
                record.pick(run)
            self._save(record.model_copy(update={"shown": run}))
            return self.get(study_id)

    def delete_run(self, study_id: str, run: int) -> None:
        """Removes one run with everything it made. The last one goes with its study only."""
        with self.lock:
            record = self._record(study_id)
            gone = record.pick(run)
            if gone.state not in (*ENDED, "queued") or len(record.runs) == 1:
                raise WrongState(gone.state)
            folder = self.run_folder(study_id, run)
            runs = [r for r in record.runs if r is not gone]
            shown = None if record.shown == run else record.shown
            deleted = sorted({*record.deleted, run})
            fields = {"runs": runs, "shown": shown, "deleted": deleted}
            self._save(record.model_copy(update=fields))
            # Out of the way first: a folder that is only half deleted is cleaned up later.
            away = private_folder(folder.parent / f"{_DELETED}{folder.name}-{run}")
            if run == 1:  # beside it lie the uploaded files and the description of the input
                for name in _LEFT:
                    if (folder / name).exists():
                        (folder / name).rename(away / name)
            else:
                folder.rename(away / "run")
        shutil.rmtree(away, ignore_errors=True)

    def delete(self, study_id: str) -> None:
        """Removes the study with everything made from it."""
        with self.lock:
            folder = self.folder(study_id)
            if any(r.state == "running" for r in self._record(study_id).runs):
                raise WrongState("running")
            del self._studies[study_id]
        # Renamed first: a folder that is only half deleted must not come back as a study.
        gone = folder.with_name(f"{_DELETED}{study_id}")
        folder.rename(gone)
        shutil.rmtree(gone, ignore_errors=True)

    def clean_up(self) -> list[tuple[str, int]]:
        """After a start: nothing is running or arriving, whatever the records say.

        Returns the runs whose job was cut short. They are marked as failed and not started
        again by themselves: a job that brought the machine down would do so again. A job that
        had its model ready keeps it: only its pictures are missing.
        """
        for left in (*self.root.glob(f"{_DELETED}*"), *self.root.glob(f"*/{RUNS}/{_DELETED}*")):
            shutil.rmtree(left, ignore_errors=True)
        for record in self._studies.values():  # a run that was deleted from the record only
            top, known = self.root / record.id, {r.run_number for r in record.runs}
            known.update(self.unlisted_runs(record.id))
            gone = [p for p in _numbered(top / RUNS) if int(p.name) not in known]
            for left in [*gone, *(top / name for name in _LEFT if 1 not in known)]:
                shutil.rmtree(left, ignore_errors=True)
        cut = []
        for study in self.all_runs():
            if study.state == "uploading":
                self.delete(study.id)
                continue
            said = read_json(self.run_folder(*study.key) / JOB_FOLDER / OUTCOME) or {}
            if study.state == "running" and said.get("state") in ENDED:
                names = ("state", "result", "run", "error", "pictures")
                ready = {k: said[k] for k in names if k in said}
                study = self.update(*study.key, finished=now(), **ready)
            if study.state == "running":
                error = {"kind": "interrupted"}
                self.update(*study.key, state="failed", finished=now(), error=error)
                cut.append(study.key)
            elif (study.pictures or {}).get("state") == "running":
                self.update(*study.key, pictures={"state": "failed", "reason": "interrupted"})
            if (study.audit or {}).get("state") == "running":
                self.update(*study.key, audit={"state": "failed", "reason": "interrupted"})
        return cut

    # -- the workspaces of the tool layer ----------------------------------------

    def set_up_workspace(self, study_id: str, entry: StudyEntry) -> None:
        """Of the first run. It is also where a later run reads what the input is, so its
        configuration stays when that run is deleted."""
        self._write_workspace(self.folder(study_id), self.get(study_id).kind, entry)

    @staticmethod
    def _write_workspace(folder: Path, kind: Kind, entry: StudyEntry) -> None:
        """What an assistant may do here: read facts of this one study and order pictures, each
        order with a person's approval."""
        policy = Policy(data_level="L1", data_classes=(kind,), enabled=CHAT_TOOLS)
        save_config(folder, WorkspaceConfig(policy=policy, studies=[entry]))

    def workspace(self, study_id: str, run: int | None = None) -> Workspace:
        return Workspace(self.run_folder(study_id, run))


def _numbered(folder: Path) -> list[Path]:
    return [p for p in folder.glob("[0-9]*") if p.name.isdecimal()]


def _seen(record: _Record, run: _OfRun) -> Study:
    about = {name: getattr(record, name) for name in _OfStudy.model_fields}
    return Study.model_construct(**about, **{n: getattr(run, n) for n in _OfRun.model_fields})
