"""Finished files of a run folder that more than one stage reads: the volume that the model was
made from, and what is not the spine in an exam of the spine.

A file is used only if it lies inside the folder and, where a hash was recorded, still matches it.
"""

from __future__ import annotations

import json
from pathlib import Path

from .focus import around_the_spine, is_spine_exam
from .hashing import HashMismatch, sidecar_path, verify_sidecar

REPORT = "fidelity-report.json"
STUDY_RECORD = "ingest/study.json"


def inside(root: Path, path: Path) -> Path | None:
    """``path`` with links resolved, if it is a file inside ``root``; otherwise None."""
    try:
        real = path.resolve(strict=True)
    except OSError:
        return None
    return real if real.is_relative_to(root) and real.is_file() else None


def as_recorded(root: Path, path: Path) -> bool:
    """Whether a file still has its recorded hash. One without a recorded hash passes."""
    # A linked sidecar could make the check read outside the folder.
    if sidecar_path(path).exists() and inside(root, sidecar_path(path)) is not None:
        try:
            verify_sidecar(path)
        except HashMismatch:
            return False
    return True


def read_json(root: Path, where: str) -> dict | None:
    path = inside(root, root / where)
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
    return data if isinstance(data, dict) else None


def volume_of_the_model(run_dir: str | Path) -> Path | None:
    """The file of the volume that the model was made from, or None."""
    root = Path(run_dir).resolve(strict=True)
    path = choose_volume(root, read_json(root, STUDY_RECORD) or {}, read_json(root, REPORT))
    real = inside(root, path) if path is not None else None
    return real if real is not None and as_recorded(root, path) else None


def not_the_spine(run_dir: str | Path) -> list[str]:
    """In an exam of the spine: the keys of what is drawn faintly at first. Otherwise none."""
    root = Path(run_dir).resolve(strict=True)
    report = read_json(root, REPORT)
    if report is None or not as_recorded(root, root / REPORT):
        return []
    if not is_spine_exam(read_json(root, STUDY_RECORD) or {}, read_json(root, "run.json") or {}):
        return []
    return around_the_spine(report.get("structures", []))


def choose_volume(root: Path, record: dict, report: dict | None) -> Path | None:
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
    named = (read_json(root, "run.json") or {}).get("stack_id")
    found = [s for _, s in stacks if named and s.get("stack_id") == named]
    provenance = read_json(root, "segment/provenance.json") or {}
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
