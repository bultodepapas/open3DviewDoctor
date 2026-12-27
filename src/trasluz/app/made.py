"""How a run was made, for a person: a few plain facts first, and the whole record behind them.

Everything here is read from what the run wrote about itself (``trasluz.core.making``, the ingest
record, the fidelity report, the records of the agent's versions). What a run did not record is
left out and never filled in from what is installed today. The page has the words.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from trasluz.core.hashing import HashMismatch
from trasluz.core.making import MAKING_KEY, RUN_NAME, Making
from trasluz.ingest import RECORD_NAME, StudyRecord
from trasluz.modeler.merge import AGENT_RECORD, AgentModel
from trasluz.modeler.records import Worker
from trasluz.modeler.versions import AGENT_FOLDER, HANDED_IN, versions
from trasluz.run import REPORT_NAME

from .files import read_json


def how_made(out: Path) -> dict[str, Any]:
    """``out`` is the folder of the run's result. ``record`` is None for a run from before runs
    recorded how they were made; the rest is then what its report says."""
    ended = read_json(out / RUN_NAME) or {}
    try:
        making = Making.model_validate(ended[MAKING_KEY]) if MAKING_KEY in ended else None
    except ValueError:  # written by a later version of the program
        making = None
    said = _from_making(making) if making else _from_report(read_json(out / REPORT_NAME) or {})
    seconds = ended.get("seconds") or {}
    return {
        **said,
        "series": _series(out, ended.get("stack_id")),
        "seconds": round(sum(seconds.values()), 1) if seconds else None,
        "states": ended.get("states"),
        "recorded": making is not None,
        "record": ended.get(MAKING_KEY),
    }


def _from_making(making: Making) -> dict[str, Any]:
    stages = {s.name: s.settings for s in making.stages}
    program, machine = making.program, making.machine
    segment, prepare = stages.get("segment"), stages.get("prepare", {})
    return {
        "program": {
            "version": program.version,
            "revision": None if program.revision == "unknown" else program.revision[:7],
            "uncommitted_changes": program.uncommitted_changes,
        },
        "segmentation": segment
        and {
            "by_model": segment.get("labels_from") == "model",
            **{k: segment.get(k) for k in ("model", "task", "version", "device", "spine_model", "handed_over")},
        },
        "refined": "refine" in stages,
        "other_series_used": len(stages.get("fuse", {}).get("used") or ()),
        "filled": prepare.get("filled"),
        "slice_interval_mm": prepare.get("slice_interval_mm"),
        "output_interval_mm": prepare.get("output_interval_mm"),
        "machine": machine.model_dump(include={"cpu", "cores", "memory_gb", "gpu"}),
    }


def _from_report(report: dict[str, Any]) -> dict[str, Any]:
    tool = next((t for t in report.get("tools", []) if t.get("role") == "segmentation"), None)
    return {
        "program": {"version": report["pipeline_version"], "revision": None}
        if report.get("pipeline_version")
        else None,
        "segmentation": tool
        and {
            "by_model": None,
            "model": tool.get("name"),
            "task": (tool.get("parameters") or {}).get("task"),
            "version": tool.get("version"),
        },
        "filled": None,
        "machine": None,
    }


def _series(out: Path, stack_id: str | None) -> dict[str, Any] | None:
    """The images it was built from. Codes and numbers only: no text of the headers."""
    path = out / "ingest" / RECORD_NAME
    if stack_id is None or not path.is_file():
        return None
    try:
        series, stack = StudyRecord.load(path).stack(stack_id)
    except (KeyError, ValueError, OSError):
        return None
    return {
        "modality": series.modality,
        "sequence": series.sequence,
        "orientation": stack.orientation,
        "slices": stack.n_slices,
        "slice_spacing_mm": stack.slice_spacing_mm,
        "voxel_size_mm": stack.voxel_size_mm,
    }


# -- the versions an agent handed in -----------------------------------------------


def version_folders(out: Path) -> dict[int, Path]:
    """Every version by number, oldest first. A run from before versions were kept has one."""
    kept = versions(out)
    if not kept and (out / AGENT_FOLDER / AGENT_RECORD).is_file():
        return {1: out / AGENT_FOLDER}
    return kept


def as_handed_in(folder: Path) -> Path | None:
    """The version of this folder before the second agent decided on it, if an audit has changed
    its files."""
    first = folder / HANDED_IN
    return first if (first / AGENT_RECORD).is_file() else None


def agent_versions(out: Path, *, whole: bool = False) -> list[dict[str, Any]]:
    """The newest first; that one is what the viewer shows beside the measured model. ``whole``:
    with everything known of who worked on it, and what each part counts as and why."""
    found = []
    for number, folder in version_folders(out).items():
        try:
            record = AgentModel.load(folder)
        except (HashMismatch, OSError, ValueError):  # damaged: it is not offered
            continue
        fields = {"audit", "audit_text", "counts", "changed", "steps", "steps_kept"}
        more = _whole(record) if whole else {}
        found.append(
            {
                "version": number,
                "modellers": _names(record.modellers),
                "auditors": _names(record.auditors),
                "written": int((folder / AGENT_RECORD).stat().st_mtime),
                "handed_in": _handed_in(folder, record),
                **record.model_dump(mode="json", include={*fields, "submission", "audit_rounds"}),
                **more,
            }
        )
    return found[::-1]


def _handed_in(folder: Path, record: AgentModel) -> dict[str, Any] | None:
    """What the version was before its audit: when, and how many parts the audit took away."""
    first = as_handed_in(folder)
    if first is None:
        return None
    try:
        before = AgentModel.load(first)
    except (HashMismatch, OSError, ValueError):
        return None
    return {
        "written": int((first / AGENT_RECORD).stat().st_mtime),
        "counts": before.model_dump(mode="json")["counts"],
        "changed": before.changed,
        "taken_away": max(0, record.counts["rejected"] - before.counts["rejected"]),
    }


def _whole(record: AgentModel) -> dict[str, Any]:
    said = record.model_dump(mode="json", include={"rules_version", "schema_version"})
    return said | {
        "modelled_with": [w.model_dump(mode="json") for w in record.modellers],
        "audited_with": [w.model_dump(mode="json") for w in record.auditors],
        "parts": [
            {
                "structure": s.key,
                **p.model_dump(
                    mode="json", include={"part", "role", "decision", "tier", "state", "numbers"}
                ),
                "reasons": [r.code for r in p.reasons],
                "cautions": [c.code for c in p.cautions],
                "steps": [h.model_dump(mode="json") for h in p.history],
            }
            for s in record.structures
            for p in s.parts
        ],
    }


def _names(workers: list[Worker]) -> list[dict[str, str | None]]:
    """Provider and model. The same one with other instructions is named once."""
    said = [{"provider": w.provider, "model": w.reported_model or w.model} for w in workers]
    return [w for n, w in enumerate(said) if w not in said[:n]]


__all__ = ["agent_versions", "as_handed_in", "how_made", "version_folders"]
