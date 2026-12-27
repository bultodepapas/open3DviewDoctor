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
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from trasluz import __version__
from trasluz.core.hashing import verify_sidecar
from trasluz.core.report import FidelityReport
from trasluz.ingest import RECORD_NAME, StudyRecord, ingest_study
from trasluz.triage import triage
from trasluz.triage.records import TriageRecord

from .errors import ToolError
from .policy import ApprovalRequest, DataClass, Policy

CONFIG = "workspace.json"
AUDIT = "audit.jsonl"
SESSION_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")

IdKind = Literal["st", "rp", "ex", "jb", "im"]


class StudyEntry(BaseModel):
    """One study. Relative paths start at the workspace."""

    model_config = ConfigDict(extra="forbid")

    source: str
    data_class: DataClass = "personal"
    labels: str | None = Field(default=None, description="A label map to use instead of a model.")
    table: str | None = Field(default=None, description="The structure table of 'labels'.")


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
        self._path = path
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {"calls": 0, "builds": 0, "ids": {}}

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

    def spend(self, what: Literal["calls", "builds"], limit: int) -> bool:
        with self._open() as state:
            if state[what] >= limit:
                return False
            state[what] += 1
            return True

    def issue(self, kind: IdKind, target: str) -> str:
        """The id of ``target`` in this session. The same target keeps its id."""
        with self._open() as state:
            for token, known in state["ids"].items():
                if known == target and token.startswith(f"{kind}_"):
                    return token
            token = f"{kind}_{secrets.token_hex(8)}"
            state["ids"][token] = target
            return token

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
        self._studies = {self._study_key(e): e for e in self.config.studies}

    # -- studies ------------------------------------------------------------

    def path(self, relative: str) -> Path:
        return (self.root / relative).resolve()

    def _study_key(self, entry: StudyEntry) -> str:
        return hashlib.sha256(str(self.path(entry.source)).encode()).hexdigest()[:16]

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
        paths = [str(self.root), str(Path.home())]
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
                digest.update(f"{f}|{stat.st_size}|{stat.st_mtime_ns}\n".encode())
        return digest.hexdigest()

    def listing(self, key: str) -> tuple[StudyRecord, TriageRecord]:
        """Ingest and triage of a study, read again only when its files changed."""
        folder = self.private / "ingest" / key
        stamp = folder / "fingerprint.txt"
        current = f"{__version__} {self.fingerprint(key)}"
        if not (stamp.is_file() and stamp.read_text(encoding="ascii") == current):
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

    def latest_report(self, study: str) -> str | None:
        """The newest finished run of a study, in its present state, that has a report."""
        current = self.fingerprint(study)
        found = []
        for path in (self.private / "runs").glob("*/run.json"):
            r = RunRecord.model_validate_json(path.read_text(encoding="utf-8"))
            same_input = r.study == study and r.fingerprint == current
            if same_input and r.state == "done" and self.report_path(r.key).is_file():
                found.append(r)
        return max(found, key=lambda r: r.started).key if found else None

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
        record = {"state": "pending", "time": now(), **request.__dict__}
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
