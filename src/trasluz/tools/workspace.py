"""The operator's side: which studies exist, where they are, and what has been built.

    DIR/workspace.json    written by the operator: studies (paths) and the policy
    DIR/private/          written by the tools, mode 0700: sessions, ingest records, runs, logs

An agent only ever holds random ids. The tables that map them to folders live in ``private/``.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from trasluz import __version__
from trasluz.core.hashing import HashMismatch, verify_sidecar
from trasluz.core.report import FidelityReport
from trasluz.ingest import RECORD_NAME, StudyRecord, ingest_study
from trasluz.modeler.records import Worker
from trasluz.triage import triage
from trasluz.triage.records import TriageRecord

from .errors import ToolError
from .policy import ApprovalRequest, DataClass, Policy

CONFIG = "workspace.json"
AUDIT = "audit.jsonl"
PATHS = "paths.json"
SESSION_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")

IdKind = Literal["st", "rp", "ex", "jb", "im", "mw"]


class StudyEntry(BaseModel):
    """One study. Relative paths start at the workspace."""

    model_config = ConfigDict(extra="forbid")

    source: str
    data_class: DataClass = "personal"
    labels: str | None = Field(default=None, description="A label map to use instead of a model.")
    table: str | None = Field(default=None, description="The structure table of 'labels'.")
    alias: str | None = Field(
        default=None,
        pattern=r"^[a-z][a-z0-9-]{0,29}$",
        description="Set by a person to tell studies apart. An agent and its provider see it.",
    )

    pictures_to_provider: bool = Field(
        default=False,
        description="A person agreed that pictures with pixels of this study's images go to the "
        "agent's provider. Asked for apart from every other consent (decision 6).",
    )

    @field_validator("alias")
    @classmethod
    def _no_date_or_number(cls, value: str | None) -> str | None:
        if value and sum(c.isdigit() for c in value) > 3:
            raise ValueError("an alias has at most 3 digits, so that no date or number fits in it")
        return value


class WorkspaceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    policy: Policy = Policy()
    studies: list[StudyEntry] = Field(default_factory=list)


class RunRecord(BaseModel):
    """One pipeline run. ``key`` depends on the input, the arguments and the version."""

    model_config = ConfigDict(extra="forbid")

    key: str
    study: str
    fingerprint: str = Field(description="Of the input files, so a changed study has no report.")
    state: Literal["running", "done", "failed"]
    started: datetime
    pid: int | None = None
    outcome: dict[str, Any] | None = None
    error_code: str | None = None
    task: str | None = Field(default=None, description="As asked for. None: by the kind of scan.")
    after_stop: str | None = Field(
        default=None, description="Key of the earlier stopped run that a person looked past."
    )

    @property
    def halted(self) -> bool:
        """It ended with a stop or a refusal, which only a person can look past."""
        ends = ("stopped", "refused")
        return self.state == "done" and (self.outcome or {}).get("status") in ends

    @property
    def alive(self) -> bool:
        """A run whose process has gone will never finish."""
        if self.state != "running" or self.pid is None:
            return False
        try:
            os.kill(self.pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            pass
        return True


def _write(path: Path, text: str) -> None:
    """Replace a file in one step, readable by its owner only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")  # mode 0600
    with os.fdopen(descriptor, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(name, path)


def append_line(path: Path, record: dict[str, Any]) -> None:
    """One JSON object per line, appended and flushed to disk. Raises ``OSError`` if it cannot."""
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(descriptor, "ab") as f:
        f.write(line.encode())
        f.flush()
        os.fsync(f.fileno())


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Session:
    """The ids issued to one caller, and how much of the budget is spent.

    Without a file it lives as long as the process. With one it spans processes, which the
    shell entry point needs.
    """

    def __init__(self, name: str, path: Path | None = None):
        if not SESSION_NAME.fullmatch(name):
            raise ValueError("a session name uses a-z, 0-9 and '-', at most 40 characters")
        self.name = name
        #: Which model calls, set by the loop that talks with it. None: not known.
        self.worker: Worker | None = None
        #: Set by the same loop: whether that model can be shown a picture, and the PNG files that
        #: the last call made for it. They are taken out at once and are never on disk.
        self.sees_pictures = False
        self.pictures: list[bytes] = []
        self._path = path
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {"calls": 0, "builds": 0, "ids": {}, "sent": []}

    @contextmanager
    def _open(self) -> Iterator[dict[str, Any]]:
        with self._lock:
            if self._path is None:
                yield self._state
                return
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._path.with_suffix(".lock"), "w", encoding="ascii") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                state = self._state
                if self._path.exists():
                    state = json.loads(self._path.read_text(encoding="utf-8"))
                yield state
                _write(self._path, json.dumps(state, indent=1) + "\n")

    def spend(
        self, what: Literal["calls", "builds", "frames", "pictures"], limit: int, amount: int = 1
    ) -> bool:
        """Take ``amount`` from a budget. False, and nothing taken, if not that much is left."""
        with self._open() as state:
            spent = state.get(what, 0) + amount
            if spent > limit:
                return False
            state[what] = spent
            return True

    def spent(self, what: str) -> int:
        with self._open() as state:
            return state.get(what, 0)

    def issue(self, kind: IdKind, target: str) -> str:
        """The id of ``target`` in this session. The same target keeps its id."""
        with self._open() as state:
            for token, known in state["ids"].items():
                if known == target and token.startswith(f"{kind}_"):
                    return token
            token = f"{kind}_{secrets.token_hex(8)}"
            state["ids"][token] = target
            return token

    def issued(self, kind: IdKind) -> dict[str, str]:
        """Every id of one kind in this session, with its target, oldest first."""
        with self._open() as state:
            return {t: v for t, v in state["ids"].items() if t.startswith(f"{kind}_")}

    def first_time(self, what: str) -> bool:
        """True once per session for the same text: whether it still has to be sent."""
        with self._open() as state:
            sent = state.setdefault("sent", [])
            if what in sent:
                return False
            sent.append(what)
            return True

    @property
    def sent(self) -> list[str]:
        """What ``first_time`` has noted. Set it back when a result never reached its reader."""
        with self._open() as state:
            return list(state.get("sent", []))

    @sent.setter
    def sent(self, what: list[str]) -> None:
        with self._open() as state:
            state["sent"] = list(what)

    def resolve(self, kind: IdKind, token: str) -> str:
        with self._open() as state:
            target = state["ids"].get(token) if token.startswith(f"{kind}_") else None
        if target is None:
            raise ToolError("unknown_id", id=token)
        return target


class Workspace:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        path = self.root / CONFIG
        if not path.is_file():
            raise FileNotFoundError(f"{path} does not exist; see 'python -m trasluz.tools.admin'")
        self.config = WorkspaceConfig.model_validate_json(path.read_text(encoding="utf-8"))
        self.private = self.root / "private"
        self.private.mkdir(mode=0o700, exist_ok=True)
        self.audit_path = self.private / AUDIT
        self._first_paths = self._keep_paths()
        self._studies = {self._study_key(e): e for e in self.config.studies}

    # -- studies ------------------------------------------------------------

    def path(self, relative: str) -> Path:
        return (self.root / relative).resolve()

    def _keep_paths(self) -> dict[str, str]:
        """Each path as the configuration writes it, to the full path it had on first use.

        Keys and fingerprints are made from the kept path. So they are those of workspaces made
        before this table existed, and they stay when the whole folder is moved.
        """
        table = self.private / PATHS
        kept = json.loads(table.read_text(encoding="utf-8")) if table.is_file() else {}
        written = [p for e in self.config.studies for p in (e.source, e.labels, e.table) if p]
        new = [p for p in dict.fromkeys(written) if p not in kept]
        for p in new:
            full = str(self.path(p))
            # After a move, another study may lie where one of these lay before.
            while any(v == full and self.path(k) != self.path(p) for k, v in kept.items()):
                full += "+"
            kept[p] = full
        if new:
            _write(table, json.dumps(kept, indent=1, ensure_ascii=False) + "\n")
        return kept

    def _study_key(self, entry: StudyEntry) -> str:
        return hashlib.sha256(self._first_paths[entry.source].encode()).hexdigest()[:16]

    def studies(self) -> dict[str, StudyEntry]:
        """The studies the policy offers to an agent."""
        allowed = self.config.policy.data_classes
        return {k: e for k, e in self._studies.items() if e.data_class in allowed}

    def study(self, key: str) -> StudyEntry:
        entry = self.studies().get(key)
        if entry is None:  # removed, or its class is no longer allowed
            raise ToolError("unknown_id")
        return entry

    def private_strings(self) -> list[str]:
        """What must never appear in a tool result."""
        paths = [str(self.root), str(Path.home()), *self._first_paths.values()]
        for e in self.config.studies:
            paths += [str(self.path(p)) for p in (e.source, e.labels, e.table) if p]
        return paths

    def fingerprint(self, key: str) -> str:
        """Changes when a file of the input is added, removed or rewritten."""
        entry = self._studies[key]
        digest = hashlib.sha256()
        for item in (entry.source, entry.labels, entry.table):
            if item is None:
                continue
            top = self.path(item)
            files = [top] if top.is_file() else sorted(p for p in top.rglob("*") if p.is_file())
            for f in files:
                stat = f.stat()
                name = self._first_paths[item] + str(f).removeprefix(str(top))
                digest.update(f"{name}|{stat.st_size}|{stat.st_mtime_ns}\n".encode())
        return digest.hexdigest()

    def number(self, key: str) -> int:
        """The place of a study among those offered, from 1."""
        return list(self.studies()).index(key) + 1

    def _listing_stamp(self, key: str) -> tuple[Path, str, bool]:
        stamp = self.private / "ingest" / key / "fingerprint.txt"
        current = f"{__version__} {self.fingerprint(key)}"
        fresh = stamp.is_file() and stamp.read_text(encoding="ascii") == current
        return stamp, current, fresh

    def is_read(self, key: str) -> bool:
        """Whether ``listing`` answers at once."""
        return self._listing_stamp(key)[2]

    def listing(self, key: str) -> tuple[StudyRecord, TriageRecord]:
        """Ingest and triage of a study, read again only when its files changed."""
        folder = self.private / "ingest" / key
        stamp, current, fresh = self._listing_stamp(key)
        if not fresh:
            shutil.rmtree(folder, ignore_errors=True)
            ingest_study(self.path(self._studies[key].source), folder)
            # The pipeline reads the study again for a build; these copies are not used.
            shutil.rmtree(folder / "volumes", ignore_errors=True)
            _write(stamp, current)
        verify_sidecar(folder / RECORD_NAME)
        study = StudyRecord.load(folder / RECORD_NAME)
        return study, triage(study)

    # -- runs ---------------------------------------------------------------

    def run_key(self, study: str, stack_id: str | None, task: str | None) -> str:
        parts = "|".join([study, self.fingerprint(study), stack_id or "", task or "", __version__])
        return hashlib.sha256(parts.encode()).hexdigest()[:16]

    def run_dir(self, key: str) -> Path:
        return self.private / "runs" / key

    def run(self, key: str) -> RunRecord | None:
        path = self.run_dir(key) / "run.json"
        if not path.is_file():
            return None
        return RunRecord.model_validate_json(path.read_text(encoding="utf-8"))

    def save_run(self, record: RunRecord) -> None:
        _write(self.run_dir(record.key) / "run.json", record.model_dump_json(indent=1) + "\n")

    def runs(self, study: str) -> list[RunRecord]:
        """Every run of a study in its present state, newest first."""
        current = self.fingerprint(study)
        found = []
        for path in (self.private / "runs").glob("*/run.json"):
            r = RunRecord.model_validate_json(path.read_text(encoding="utf-8"))
            if r.study == study and r.fingerprint == current:
                found.append(r)
        return sorted(found, key=lambda r: r.started, reverse=True)

    def finished(self, study: str) -> list[RunRecord]:
        return [r for r in self.runs(study) if r.state == "done"]

    @contextmanager
    def starting(self, study: str) -> Iterator[None]:
        """Held while deciding whether a run may start, so that two calls cannot both decide."""
        folder = self.private / "runs"
        folder.mkdir(exist_ok=True)
        with open(folder / f".{study}.lock", "w", encoding="ascii") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def report_path(self, run_key: str) -> Path:
        """The copy of the fidelity report with approved names, the only one the tools read."""
        return self.run_dir(run_key) / "agent-report.json"

    def report(self, run_key: str) -> FidelityReport:
        verify_sidecar(self.report_path(run_key))
        return FidelityReport.load(self.report_path(run_key))

    # -- records for the operator -------------------------------------------

    def session(self, name: str) -> Session:
        """A session that is kept on disk under its name."""
        return Session(name, self.private / "sessions" / f"{name}.json")

    def log_error(self, where: str, error: BaseException) -> None:
        """The full error, for the operator. The agent gets a code."""
        record = {"time": now(), "where": where, "error": f"{type(error).__name__}: {error}"}
        try:
            append_line(self.private / "errors.jsonl", record)
        except OSError:
            pass  # the call already fails; a second failure adds nothing


class FileApprovals:
    """Approval outside the conversation: the call is parked in a file until a person grants it.

    A grant is valid once, for exactly the same tool, arguments and session.
    """

    def __init__(self, workspace: Workspace):
        self.folder = workspace.private / "approvals"

    def __call__(self, request: ApprovalRequest) -> bool:
        path = self.folder / f"{request.approval_id}.json"
        if path.is_file() and json.loads(path.read_text(encoding="utf-8"))["state"] == "granted":
            path.unlink()
            return True
        record = {"state": "pending", "time": now(), **asdict(request)}
        _write(path, json.dumps(record, indent=1, ensure_ascii=False) + "\n")
        return False

    def pending(self) -> list[dict[str, Any]]:
        records = [
            json.loads(p.read_text(encoding="utf-8")) for p in sorted(self.folder.glob("*.json"))
        ]
        return [r for r in records if r["state"] == "pending"]

    def grant(self, approval_id: str) -> None:
        if not re.fullmatch(r"[0-9a-f]{12}", approval_id):
            raise ValueError("an approval id is 12 characters from 0-9 and a-f")
        path = self.folder / f"{approval_id}.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        _write(
            path, json.dumps({**record, "state": "granted"}, indent=1, ensure_ascii=False) + "\n"
        )


class TextApprovals:
    """Texts that a person must approve before a patient, or anyone for a model's text, sees them.

    The id is the hash of the text, so an approval holds for that text and no other. A model's
    text that was approved is the one in use for its report, audience and language.
    """

    def __init__(self, workspace: Workspace):
        self.folder = workspace.private / "texts"

    def _path(self, approval_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{12}", approval_id):
            raise ValueError("an approval id is 12 characters from 0-9 and a-f")
        return self.folder / f"{approval_id}.json"

    @staticmethod
    def _id(run: str, text: dict[str, Any]) -> str:
        body = json.dumps([run, text], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(body.encode()).hexdigest()[:12]

    def _read(self, path: Path) -> dict[str, Any]:
        record = json.loads(path.read_text(encoding="utf-8"))
        if self._id(record["run"], record["text"]) != path.stem:
            raise HashMismatch(f"{path} changed after it was written")
        return record

    def submit(self, run: str, text: dict[str, Any]) -> tuple[str, bool]:
        """The id of this text and whether a person has approved it."""
        approval_id = self._id(run, text)
        path = self._path(approval_id)
        if path.is_file():
            return approval_id, self._read(path)["state"] == "approved"
        record = {
            "approval_id": approval_id,
            "state": "waiting",
            "time": now(),
            "run": run,
            "text": text,
        }
        _write(path, json.dumps(record, indent=1, ensure_ascii=False) + "\n")
        return approval_id, False

    def records(self) -> list[dict[str, Any]]:
        """Oldest first, by the time they were handed in or approved."""
        return sorted((self._read(p) for p in self.folder.glob("*.json")), key=lambda r: r["time"])

    def in_use(self, run: str, audience: str, language: str) -> dict[str, Any] | None:
        """The model's text that a person approved last, or None: then the templates are used."""
        found = None
        for r in self.records():
            text = r["text"]
            about = (r["run"], text["audience"], text["language"]) == (run, audience, language)
            if about and text["source"] == "model" and r["state"] == "approved":
                found = r
        return found

    def waiting(self) -> list[dict[str, Any]]:
        return [r for r in self.records() if r["state"] == "waiting"]

    def grant(self, approval_id: str) -> None:
        path = self._path(approval_id)
        record = {**self._read(path), "state": "approved", "time": now()}
        _write(path, json.dumps(record, indent=1, ensure_ascii=False) + "\n")
