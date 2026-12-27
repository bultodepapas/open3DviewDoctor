"""The studies of this installation, one folder and one record each. The records are the queue.

    DIR/studies/<id>/study.json      written by the service only
    DIR/studies/<id>/upload/         the files as received, under generated names
    DIR/studies/<id>/job/            what the worker process says about itself
    DIR/patients.json                the patients a professional sorts them by (patients.py)
    DIR/studies/<id>/workspace.json  and private/: a workspace of trasluz.tools with this one study

Each study has a workspace of its own, so an assistant that is asked about one study cannot list
or open another.
"""

from __future__ import annotations

import re
import secrets
import shutil
import threading
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from trasluz.tools import Policy, StudyEntry, Workspace, WorkspaceConfig
from trasluz.tools.admin import save_config

from .files import now, private_folder, read_json, write_private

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
)
#: All that the second agent gets, in a session of its own.
AUDIT_TOOLS = ("audit_get", "audit_decide")

_ID = re.compile(r"[0-9a-f]{16}")
RECORD = "study.json"


class Study(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    number: int = Field(description="For people, in the order of arrival.")
    kind: Kind
    scan: Scan | None = Field(default=None, description="As stated by the person, for NIfTI only.")
    state: State = "uploading"
    created: str
    queued: str | None = None
    started: str | None = None
    finished: str | None = None
    files: int = 0
    bytes: int = 0
    run: str | None = Field(default=None, description="Name of the run folder with the result.")
    result: dict[str, Any] | None = Field(default=None, description="Of the tool build_model.")
    error: dict[str, str] | None = Field(default=None, description="'kind' and maybe 'detail'.")
    pictures: dict[str, str] | None = Field(default=None, description="'state' and maybe 'reason'.")
    orders: bool = Field(default=False, description="Pictures ordered in the chat are waiting.")
    consent: str | None = Field(
        default=None, description="Who may receive facts about this study, as a person allowed it."
    )
    modelling: bool = Field(
        default=False, description="A person lets the agent work on copies of this model."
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
    patient: str | None = Field(default=None, description="Id of a patient. None: not sorted yet.")
    audit: dict[str, str] | None = Field(
        default=None, description="Of the second agent: 'state' (running, done, failed), 'reason'."
    )


class UnknownStudy(KeyError):
    pass


class WrongState(RuntimeError):
    """The study is not in a state in which this can be done."""


class Store:
    def __init__(self, root: Path):
        self.root = private_folder(root)
        self.lock = threading.RLock()
        self._studies: dict[str, Study] = {}
        for path in sorted(self.root.glob(f"*/{RECORD}")):
            record = read_json(path)
            if record is not None and _ID.fullmatch(path.parent.name):
                self._studies[path.parent.name] = Study.model_validate(record)

    def folder(self, study_id: str) -> Path:
        """Of a known study. The id is looked up, so no path can be built from a request."""
        self.get(study_id)
        return self.root / study_id

    def all(self) -> list[Study]:
        with self.lock:
            return sorted(self._studies.values(), key=lambda s: s.number, reverse=True)

    def get(self, study_id: str) -> Study:
        with self.lock:
            found = self._studies.get(study_id)
            if found is None:
                raise UnknownStudy(study_id)
            return found

    def create(self, kind: Kind, scan: Scan | None = None, **own: str | None) -> Study:
        """``own``: ``name``, ``note`` and ``patient``, as the person gave them."""
        with self.lock:
            number = 1 + max((s.number for s in self._studies.values()), default=0)
            study = Study(
                id=secrets.token_hex(8), number=number, kind=kind, scan=scan, created=now(), **own
            )
            private_folder(self.root / study.id / "upload")
            return self._save(study)

    def update(self, study_id: str, *, only: tuple[State, ...] | None = None, **fields) -> Study:
        """Changes a record. ``only``: refuse unless the study is in one of these states."""
        with self.lock:
            study = self.get(study_id)
            if only is not None and study.state not in only:
                raise WrongState(study.state)
            return self._save(study.model_copy(update=fields))

    def _save(self, study: Study) -> Study:
        write_private(self.root / study.id / RECORD, study.model_dump_json(indent=1) + "\n")
        self._studies[study.id] = study
        return study

    def delete(self, study_id: str) -> None:
        """Removes the study with everything made from it."""
        with self.lock:
            folder = self.folder(study_id)
            if self.get(study_id).state == "running":
                raise WrongState("running")
            del self._studies[study_id]
        # Renamed first: a folder that is only half deleted must not come back as a study.
        gone = folder.with_name(f".deleted-{study_id}")
        folder.rename(gone)
        shutil.rmtree(gone, ignore_errors=True)

    def clean_up(self) -> list[str]:
        """After a start: nothing is running or arriving, whatever the records say.

        Returns the studies whose job was cut short. They are marked as failed and not started
        again by themselves: a job that brought the machine down would do so again.
        """
        for left in self.root.glob(".deleted-*"):
            shutil.rmtree(left, ignore_errors=True)
        cut = []
        for study in self.all():
            if study.state == "uploading":
                self.delete(study.id)
            elif study.state == "running":
                self.update(study.id, state="failed", finished=now(), error={"kind": "interrupted"})
                cut.append(study.id)
            elif (study.pictures or {}).get("state") == "running":
                self.update(study.id, pictures={"state": "failed", "reason": "interrupted"})
            if (study.audit or {}).get("state") == "running":
                self.update(study.id, audit={"state": "failed", "reason": "interrupted"})
        return cut

    # -- the workspace of the tool layer ----------------------------------------

    def set_up_workspace(self, study_id: str, entry: StudyEntry) -> None:
        """What an assistant may do here: read facts of this one study and order pictures, each
        order with a person's approval."""
        study = self.get(study_id)
        policy = Policy(
            data_level="L1",
            data_classes=(study.kind,),
            enabled=CHAT_TOOLS,
        )
        save_config(self.folder(study_id), WorkspaceConfig(policy=policy, studies=[entry]))

    def workspace(self, study_id: str) -> Workspace:
        return Workspace(self.folder(study_id))
