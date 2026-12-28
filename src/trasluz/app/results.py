"""What the result page shows of a finished study. Every sentence comes from ``trasluz.tools``.

Nothing here writes wording: a report is the answer of ``get_report`` with its approved texts, a
picture is what ``render_status`` accepted. An answer without words is a code, for which the page
has a sentence of its own.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import threading
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import IO, Any

from pydantic import RootModel

from trasluz.core.hashing import HashMismatch, sha256_file
from trasluz.core.report import NOTICE_EN, NOTICE_ES
from trasluz.explain import build_facts
from trasluz.modeler.merge import AGENT_RECORD, AgentModel
from trasluz.run import REPORT_NAME
from trasluz.serve.study import (
    AGENT,
    AGENT_FILES,
    AGENT_ILLUSTRATIONS,
    LEVEL_INDEX,
    StudyFiles,
    add_agent_version,
    inside,
    study_files,
)
from trasluz.tools import Registry, Session, ToolError, Workspace, pictures, wording
from trasluz.tools.context import Context
from trasluz.tools.schemas import RenderStatusIn

from . import made
from .files import read_json
from .job import JOB_FOLDER, OUTCOME, PROGRESS, service_registry
from .store import Store, Study

#: The stages a person sees, in order.
STAGES = ("read", "segment", "surface", "check", "levels", "export", "pictures")
#: The file whose presence says that a stage is over.
_LEAVES = {
    "read": "ingest/study.json.sha256",
    "segment": "segment/structures.json.sha256",
    "surface": "mesh/meshes.json",
    "check": f"{REPORT_NAME}.sha256",
    "levels": LEVEL_INDEX,
    "export": "run.json.sha256",
}
_VIDEO = "turntable.mp4"
AUDIENCE = "clinician"  # its fixed wording needs no person's approval (trasluz/tools/README.md)


class _Json(RootModel[Any]):
    """Any JSON, for a function that takes a model."""


class NoResult(LookupError):
    """This study has no report, no picture or no file of that name."""


class Results:
    def __init__(self, store: Store):
        self._store = store
        self._lock = threading.Lock()
        self._files: dict[Path, StudyFiles] = {}
        #: Run folder to the time of the agent's version that ``_files`` knows.
        self._agent_seen: dict[Path, int | None] = {}
        #: Study, number of the run, name of its folder, with measurements.
        self._reports: dict[tuple[str, int, str, bool], dict[str, Any]] = {}
        #: Folder of a version to the times of its record and of the model it changes.
        self._versions: dict[Path, tuple[tuple[int | None, ...], StudyFiles]] = {}
        self._pictures: dict[Path, dict[str, Any]] = {}

    def forget(self, study: Study) -> None:
        """After a study or one of its runs was deleted: nothing of it is kept in memory."""
        folder = self._store.root / study.id
        with self._lock:
            for kept in (self._files, self._agent_seen, self._pictures, self._versions):
                for path in [p for p in kept if p.is_relative_to(folder)]:
                    del kept[path]
            for key in [k for k in self._reports if k[0] == study.id]:
                del self._reports[key]

    # -- while it runs --------------------------------------------------------------

    def stage(self, study: Study) -> str | None:
        """The stage a running job is in, read from the files each stage leaves behind."""
        if study.state != "running":
            return None
        folder = self._store.run_folder(*study.key)
        step = (read_json(folder / JOB_FOLDER / PROGRESS) or {}).get("step")
        if step == "pictures":
            return "pictures"
        runs = sorted((folder / "private" / "runs").glob("*/out"))
        if not runs:
            return "read"
        left = [stage for stage, name in _LEAVES.items() if (runs[-1] / name).is_file()]
        # After the last stage that left its file: a run without a model has no levels.
        return STAGES[STAGES.index(left[-1]) + 1] if left else "read"

    def seconds(self, study: Study) -> dict[str, float]:
        """Measured on this machine, for the technical record: the pipeline's own stages, then
        the pictures."""
        folder = self._store.run_folder(*study.key)
        found: dict[str, float] = {}
        if study.run:
            found |= (read_json(self._run(study) / "out" / "run.json") or {}).get("seconds", {})
        said = (read_json(folder / JOB_FOLDER / OUTCOME) or {}).get("seconds", {})
        return found | {k: v for k, v in said.items() if k.startswith("render_")}

    # -- the record of the run -----------------------------------------------------------

    def out(self, study: Study) -> Path:
        """What the pipeline left, also of a run that ended without a report."""
        if study.run is not None:
            return self._run(study) / "out"
        left = sorted((self._store.run_folder(*study.key) / "private" / "runs").glob("*/out"))
        if not left:
            raise NoResult
        return left[-1]

    def how_made(self, study: Study) -> dict[str, Any]:
        try:
            out = self.out(study)
        except NoResult:  # it ended before the pipeline did
            return {"record": None, "agent_versions": []}
        return made.how_made(out) | {"agent_versions": made.agent_versions(out)}

    def agent_versions(self, study: Study) -> list[dict[str, Any]]:
        """Every version that agents handed in for this run, with all that is known of each."""
        return made.agent_versions(self.out(study), whole=True)

    def version_numbers(self, study: Study) -> list[int]:
        return list(made.version_folders(self.out(study)))

    def model_versions(self, study: Study) -> list[dict[str, int | bool]]:
        """Reuse the viewer's checked files and its cache, including the measured-model binding."""

        def changed(number: int, original: bool) -> bool:
            try:
                agent = self.viewer_files(study, number, original).agent
                return bool(agent and agent.changed)
            except (NoResult, OSError):
                return False

        choices = []
        for number, folder in reversed(made.version_folders(self.out(study)).items()):
            revised = changed(number, False)
            original = made.as_handed_in(folder) is not None and changed(number, True)
            if revised or original:
                choices.append({"version": number, "changed": revised, "original": original})
        return choices

    # -- the viewer --------------------------------------------------------------------

    def _run(self, study: Study) -> Path:
        if study.run is None:
            raise NoResult
        return self._store.run_folder(*study.key) / "private" / "runs" / study.run

    def around_the_spine(self, study: Study) -> bool:
        """An exam of the spine in whose model something else is drawn faintly at first."""
        try:
            return bool(self.viewer_files(study).around)
        except NoResult:
            return False

    def viewer_files(
        self, study: Study, version: int | None = None, handed_in: bool = False
    ) -> StudyFiles:
        """The files the viewer may read. Their hashes are checked once, on first use.

        ``version``: one that an agent handed in, in the place of the current one; with
        ``handed_in`` as it was before its audit."""
        if version is not None:
            return self._version_files(study, version, handed_in)
        images = self._store.run_folder(*study.key) / "images"
        root = images if study.run is None else self._run(study) / "out"
        if not root.is_dir() or study.result is None:
            raise NoResult
        with self._lock:
            latest = _written(root / AGENT_FILES[1])
            if root not in self._files:
                self._files[root] = study_files(root)
            elif latest != self._agent_seen[root]:
                add_agent_version(self._files[root])
            files = self._files[root]
            # While it is being replaced its two files do not fit: look again next time.
            self._agent_seen[root] = latest if files.agent is not None else None
            return files

    def _version_files(self, study: Study, version: int, handed_in: bool) -> StudyFiles:
        """The run's own files with another version of the agent's, under the same names."""
        now = self.viewer_files(study)
        folder = made.version_folders(now.root).get(version)
        if folder is not None and handed_in:
            folder = made.as_handed_in(folder)
        if folder is None or "model.glb" not in now.files:
            raise NoResult
        seen = (_written(folder / AGENT_RECORD), _written(now.files["model.glb"]))
        with self._lock:
            kept = self._versions.get(folder)
        if kept and kept[0] == seen:
            return kept[1]
        try:
            record = AgentModel.load(folder)
        except (HashMismatch, OSError, ValueError):
            raise NoResult from None
        if record.measured_model_sha256 != sha256_file(now.files["model.glb"]):
            raise NoResult
        served = {name for name in now.files if not name.startswith(f"{AGENT}/")}
        files = replace(now, files={n: now.files[n] for n in now.files if n in served})
        files.withheld = [name for name in now.withheld if name != AGENT]
        files.agent = record
        if record.changed:
            names = [*AGENT_FILES, *([AGENT_ILLUSTRATIONS] if record.illustrations else [])]
            files.files |= {name: folder / Path(name).name for name in names}
        with self._lock:
            self._versions[folder] = (seen, files)
        return files

    def fitted(self, study: Study, raw: bytes) -> bytes:
        """The viewer's texts in the words that hold for this kind of study: only a person's own
        scan is "your scan". The Report page gets the same from the tool layer."""
        if study.run is None or study.result is None:
            return raw
        report = self._store.workspace(*study.key).report(study.run)
        scan = wording.modality(build_facts(report)) if report is not None else None
        text = _Json.model_validate_json(raw)
        return (
            wording.fit(text, study.kind, study.result["has_3d_model"], scan)
            .model_dump_json()
            .encode()
        )

    def agent_version(self, study: Study) -> dict[str, Any] | None:
        """What the page says about the version an agent worked on. ``id`` changes with it."""
        try:
            record = self.viewer_files(study).agent
        except (NoResult, OSError):
            return None
        if record is None:
            return None
        said = record.model_dump(
            mode="json", include={"changed", "audit", "audit_text", "note", "counts"}
        )
        # Of the whole record: an illustration or a decision can change and the model stay the same.
        whole = hashlib.sha256(record.model_dump_json().encode()).hexdigest()
        return said | {"id": whole[:16]}

    def has_images(self, study: Study) -> bool:
        try:
            return bool({"volume.nii.gz", "model.glb"} & self.viewer_files(study).files.keys())
        except (NoResult, OSError):
            return False

    # -- the report --------------------------------------------------------------------

    def _registry(self, study: Study) -> tuple[Registry, str]:
        if study.run is None:
            raise NoResult
        registry = service_registry(self._store.workspace(*study.key), session=Session("page"))
        return registry, registry.session.issue("rp", study.run)

    def report(self, study: Study, *, measurements: bool = False) -> dict[str, Any]:
        """The whole fidelity report in words, both languages."""
        key = (*study.key, study.run or "", measurements)
        if key in self._reports:
            return self._reports[key]
        registry, report_id = self._registry(study)
        asked = {"report_id": report_id, "include_measurements": measurements}
        whole = _ok(registry.call("get_report", asked))
        for page in range(2, whole["pages"] + 1):
            more = _ok(registry.call("get_report", {**asked, "page": page}))
            for part in ("structures", "measurements"):
                if part in more:
                    whole[part] = [*whole.get(part, []), *more[part]]
        # The label of the text comes with the text: a draft of fixed wording, or a model's.
        parts: dict[str, dict[str, str]] = {"summary": {}, "draft_note": {}, "ai_label": {}}
        for language in ("en", "es"):
            asked = {"report_id": report_id, "language": language, "audience": AUDIENCE}
            text = _ok(registry.call("get_report_text", asked))["text"]
            for part, said in parts.items():
                if words := text["summary"] if part == "summary" else text["shared"].get(part):
                    said[language] = words
        whole |= {part: said for part, said in parts.items() if said}
        for name in ("report_id", "page", "pages", "must_say"):  # for an assistant, not a page
            whole.pop(name, None)
        self._reports[key] = whole
        return whole

    def preview(self, study: Study) -> dict[str, Any]:
        """Exactly what the tool get_report gives an assistant: its first page."""
        registry, report_id = self._registry(study)
        return _ok(registry.call("get_report", {"report_id": report_id}))

    # -- the pictures --------------------------------------------------------------------

    def orders(self, study: Study) -> list[dict[str, Any]]:
        """Every picture order of this result with its pictures, oldest first."""
        if study.run is None:
            return []
        workspace = self._store.workspace(*study.key)
        found = []
        for path in sorted((workspace.private / "sessions").glob("*.json")):
            session = workspace.session(path.stem)
            for job, target in session.issued("jb").items():
                folder = self._run(study) / "jobs" / job
                if target.startswith(f"{study.run}/") and (folder / pictures.ORDER_FILE).is_file():
                    try:
                        order = self._order(workspace, session, folder)
                    except (ToolError, ValueError) as error:  # one order must not hide the rest
                        workspace.log_error("order", error)
                        continue
                    found.append((folder.stat().st_mtime, order))
        return [order for _, order in sorted(found, key=lambda pair: pair[0])]

    def order(self, study: Study, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """A picture order of a person, through the tool that an assistant would use."""
        if study.run is None:
            raise NoResult
        workspace = self._store.workspace(*study.key)
        session = workspace.session("page")
        registry = service_registry(workspace, session=session, rendered_by="service")
        report_id = session.issue("rp", study.run)
        return _ok(registry.call(tool, arguments | {"report_id": report_id}))

    def _order(self, workspace: Workspace, session: Session, folder: Path) -> dict[str, Any]:
        """The tool layer decides whether the pictures may be used: they need a record that fits
        the order and says that no vertex moved."""
        if folder in self._pictures:
            return self._pictures[folder]
        policy = workspace.config.policy
        context = Context(workspace, session, policy, rendered_by="service")
        said = pictures.render_status(context, RenderStatusIn(job_id=folder.name))
        order = said.model_dump(mode="json", exclude_none=True)
        done = order["status"] == "rendered"
        for picture in order["pictures"]:
            view = picture.get("view")
            picture["file"] = (f"{view}.png" if view else _VIDEO) if done else None
        if order["status"] != "queued":
            self._pictures[folder] = order
        return order

    def picture(self, study: Study, job: str, name: str) -> Path:
        """The file of a picture that may be used."""
        for order in self.orders(study):
            if order["job_id"] == job and name in {p["file"] for p in order["pictures"]}:
                renders = self._run(study) / "jobs" / job / "renders"
                path = inside(renders.resolve(), renders / name)
                if path is not None:
                    return path
        raise NoResult

    def picture_archive(self, study: Study) -> IO[bytes]:
        """All pictures in one ZIP with the notice, in a temporary file."""
        archive = tempfile.TemporaryFile()  # noqa: SIM115 - the caller closes it
        n = 0
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as z:
            for number, order in enumerate(self.orders(study), 1):
                for picture in order["pictures"]:
                    if picture["file"]:
                        path = self.picture(study, order["job_id"], picture["file"])
                        z.write(path, f"{number:02d}-{order.get('look') or order['drawing']}-{picture['file']}")
                        n += 1
            z.writestr("NOTICE.txt", f"{NOTICE_EN}\n\n{NOTICE_ES}\n")
        if not n:
            archive.close()
            raise NoResult
        archive.seek(0)
        return archive

    # -- downloads ------------------------------------------------------------------------

    def downloads(self, study: Study) -> dict[str, int]:
        """What can be taken away, with its size in bytes. The archive's size is not known."""
        try:
            files = self.viewer_files(study).manifest()["files"]
        except NoResult:
            return {}
        found = {k: files[name] for k, name in _DOWNLOADS.items() if name in files}
        if any(p["file"] for order in self.orders(study) for p in order["pictures"]):
            found["pictures.zip"] = 0
        return found

    def download(self, study: Study, name: str) -> Path:
        served = _DOWNLOADS.get(name)
        path = self.viewer_files(study).open_path(served) if served else None
        if path is None:
            raise NoResult
        return path


#: Name for the person to the name the viewer's files have.
_DOWNLOADS = {
    "model.glb": "model.glb",
    "model-agent.glb": AGENT_FILES[0],
    "model-agent-illustrations.glb": AGENT_ILLUSTRATIONS,
    "agent-model.json": AGENT_FILES[1],
    "fidelity-report.json": "report.json",
}


def _written(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _ok(answer: dict[str, Any]) -> dict[str, Any]:
    if not answer["ok"]:
        raise ToolError(answer["error"]["code"])
    # A copy: what is kept here must not change with what the page is sent.
    return json.loads(json.dumps(answer["result"]))
