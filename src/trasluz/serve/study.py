"""Which files of a run folder the viewer may read, and what it is told about them.

The browser never sees a path of this machine. It asks for one of the fixed names in
``StudyFiles.files``; nothing else in the folder can be reached.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from trasluz.core.hashing import HashMismatch, sha256_file, sidecar_path, verify_sidecar
from trasluz.tools.wording import draft_note

from .focus import around_the_spine, is_spine_exam

#: Folder of the levels of detail in a run folder, and the index that names its files.
LEVELS = "levels"
LEVEL_INDEX = f"{LEVELS}/levels.json"

#: Fixed names under /study/ and where each file sits in a run folder. The volume is
#: added by :func:`_choose_volume`.
FIXED_FILES = {
    "report.json": "fidelity-report.json",
    "model.glb": "model.glb",
    "explanation-patient.json": "explanation-patient.json",
    "explanation-clinician.json": "explanation-clinician.json",
    "structures.json": "segment/structures.json",
    "labels.nii.gz": "segment/labels.nii.gz",
}
VOLUME = "volume.nii.gz"
#: A version of the model that an agent worked on, beside the measured one (decision 30).
AGENT = "agent"
AGENT_FILES = tuple(f"{AGENT}/{name}" for name in ("model-agent.glb", "agent-model.json"))
#: What the agent drew past the edge of the scan. Only there if the record names it.
AGENT_ILLUSTRATIONS = f"{AGENT}/model-agent-illustrations.glb"


@dataclass
class StudyFiles:
    root: Path
    files: dict[str, Path] = field(default_factory=dict)
    withheld: list[str] = field(default_factory=list)
    """Names whose content does not match the recorded hash. They are not served."""
    reasons: list[str] = field(default_factory=list)
    """Messages of the hard checks that failed, for a run that has no model."""
    report_sha256: str | None = None
    agent: Any | None = None
    """The record of the agent's version (``AgentModel``), if there is one that is whole."""
    around: list[str] = field(default_factory=list)
    """In an exam of the spine: what is not the spine, drawn faintly at first (focus.py)."""

    def open_path(self, name: str) -> Path | None:
        """The file for a served name, or None. Checked again on every request."""
        path = self.files.get(name)
        return inside(self.root, path) if path else None

    def manifest(self) -> dict:
        sizes = {}
        for name in self.files:
            path = self.open_path(name)
            if path is not None:
                sizes[name] = path.stat().st_size
        return {
            "schema_version": "1",
            "draft_note": draft_note(),  # goes with every text of fixed wording
            "files": sizes,
            "withheld": self.withheld,
            "stop_reasons": self.reasons,
            "report_sha256": self.report_sha256,
            "around_the_spine": self.around,
        }


def inside(root: Path, path: Path) -> Path | None:
    """``path`` with links resolved, if it is a file inside ``root``; otherwise None."""
    try:
        real = path.resolve(strict=True)
    except OSError:
        return None
    return real if real.is_relative_to(root) and real.is_file() else None


def study_files(run_dir: str | Path) -> StudyFiles:
    """Select the files to serve and check each one against its recorded hash."""
    root = Path(run_dir).resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(f"{run_dir} is not a run folder")
    study = StudyFiles(root)
    wanted = {name: root / where for name, where in FIXED_FILES.items()}
    record = _read_json(root, "ingest/study.json") or {}
    report = _read_json(root, FIXED_FILES["report.json"])
    volume = _choose_volume(root, record, report)
    if volume is not None:
        wanted[VOLUME] = volume
    if inside(root, wanted["model.glb"]) is None and report is None:
        study.reasons = _failed_checks(record)
    for name, path in wanted.items():
        if inside(root, path) is None:
            continue
        # A linked sidecar could make the check read outside the folder.
        if sidecar_path(path).exists() and inside(root, sidecar_path(path)) is not None:
            try:
                verify_sidecar(path)
            except HashMismatch:
                study.withheld.append(name)
                continue
        study.files[name] = path
    if "model.glb" in study.files:
        _add_levels(study)
        add_agent_version(study)
    if "report.json" in study.files:
        study.report_sha256 = sha256_file(study.files["report.json"])
        if is_spine_exam(record, _read_json(root, "run.json") or {}):
            study.around = around_the_spine((report or {}).get("structures", []))
    return study


def add_agent_version(study: StudyFiles) -> None:
    """Look for the agent's version again: it changes while the study is open. Its files are
    served only if a change was accepted, and only if they were made from this very model."""
    study.agent = None
    study.withheld = [name for name in study.withheld if name != AGENT]
    for name in (*AGENT_FILES, AGENT_ILLUSTRATIONS):
        study.files.pop(name, None)
    folder = study.root / AGENT
    found = [study.root / name for name in AGENT_FILES]
    if "model.glb" not in study.files or inside(study.root, found[1]) is None:
        return
    # The modeller is an optional part, so it is asked for only where it left something.
    from trasluz.modeler.merge import AgentModel

    try:
        _whole(study.root, found)
        record = AgentModel.load(folder)
        if record.illustrations is not None:
            _whole(study.root, [study.root / AGENT_ILLUSTRATIONS])
        if record.measured_model_sha256 != sha256_file(study.files["model.glb"]):
            raise HashMismatch(f"{AGENT} belongs to another model")
    except (HashMismatch, OSError, ValueError):
        study.withheld.append(AGENT)
        return
    study.agent = record
    if record.changed:
        study.files |= dict(zip(AGENT_FILES, found, strict=True))
        if record.illustrations is not None:
            study.files[AGENT_ILLUSTRATIONS] = study.root / AGENT_ILLUSTRATIONS


def _whole(root: Path, files: list[Path]) -> None:
    if any(inside(root, p) is None for f in files for p in (f, sidecar_path(f))):
        raise HashMismatch(f"{AGENT} is not whole")


def _add_levels(study: StudyFiles) -> None:
    """The lighter versions of the model, all or none: a viewer that has the index may ask for
    any file it names. Only the names in the index are served, each checked against its hash."""
    root = study.root
    index = _read_json(root, LEVEL_INDEX)
    if index is None:
        return
    try:
        hashes = {f["file"]: f["sha256"] for level in index["levels"] for f in level["files"]}
        found = {f"{LEVELS}/{name}": root / LEVELS / name for name in hashes}
        if not hashes or any(inside(root / LEVELS, p) is None for p in found.values()):
            return
        if any(sha256_file(root / LEVELS / name) != digest for name, digest in hashes.items()):
            study.withheld.append(LEVELS)
            return
    except (KeyError, TypeError, OSError, ValueError):
        return
    study.files |= {LEVEL_INDEX: root / LEVEL_INDEX, **found}


def _read_json(root: Path, where: str) -> dict | None:
    path = inside(root, root / where)
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _choose_volume(root: Path, record: dict, report: dict | None) -> Path | None:
    """The volume the model was built from. Never a guess: None when it is not certain.

    The report does not name the stack. The segmentation's input hash identifies it
    exactly; without one, the source hash, the matrix and the voxel size must single out
    one stack. A refused run has no report, so its volume is shown only if there is one.
    """
    stacks = [
        (series, stack)
        for series in record.get("series", [])
        for stack in series.get("stacks", [])
        if stack.get("volume_file")
    ]
    # The run's own record names the stack; older run folders have no such record.
    named = (_read_json(root, "run.json") or {}).get("stack_id")
    found = [s for _, s in stacks if named and s.get("stack_id") == named]
    provenance = _read_json(root, "segment/provenance.json") or {}
    used = provenance.get("input_sha256")
    if not found:
        found = [s for _, s in stacks if used and s.get("volume_sha256") == used]
    if not found and report is not None:
        sources = {s.get("sha256") for s in report.get("source", [])}
        got = report.get("acquisition", {})
        found = [
            stack
            for series, stack in stacks
            if series.get("sha256") in sources
            and list(stack.get("shape", [])) == list(got.get("shape", []))
            and _close(stack.get("voxel_size_mm"), got.get("voxel_size_mm"))
        ]
    if not found and report is None:
        found = [s for _, s in stacks]
    if len(found) != 1:
        return None
    return root / "ingest" / found[0]["volume_file"]


def _close(a: list[float] | None, b: list[float] | None) -> bool:
    return bool(a and b and len(a) == len(b)) and all(
        abs(x - y) < 1e-3 for x, y in zip(a, b, strict=True)
    )


def _failed_checks(record: dict) -> list[str]:
    gates = list(record.get("study_gates", []))
    for series in record.get("series", []):
        for stack in series.get("stacks", []):
            gates += stack.get("gates", [])
    messages = [
        g["message"] for g in gates if g.get("kind") == "hard" and g.get("outcome") == "fail"
    ]
    return list(dict.fromkeys(messages))
