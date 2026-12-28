"""The history of a study: every run and every version that agents handed in, on one line of time.

Nothing is measured, judged or summed up in words here. What a run or a version says of itself
comes from ``results`` and ``made``, what differs in the settings from ``trasluz.compare``, a
measured comparison only if a person asked for it before (``comparing``), and the remarks are
somebody's own words. The page has the sentences.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from trasluz import __version__
from trasluz.compare import how_made
from trasluz.core.hashing import HashMismatch
from trasluz.run import REPORT_NAME

from .comparing import Comparisons, Pick
from .files import now
from .made import version_folders
from .recipes import describe
from .remarks import Remark, Remarks
from .results import NoResult, Results
from .store import Store, Study

#: Of the download, for a program that reads it.
FORMAT = 1


class History:
    def __init__(self, store: Store, results: Results, comparisons: Comparisons, remarks: Remarks):
        self._store = store
        self._results = results
        self._comparisons = comparisons
        self._remarks = remarks

    def of(self, study_id: str, *, whole: bool = False) -> dict[str, Any]:
        """The newest first. ``whole``, for the download: with the record that each run wrote about
        itself, with what each part of a version counts as, and with whole comparisons."""
        study, runs = self._store.get(study_id), self._store.runs(study_id)
        fields = {"id", "number", "name", "note", "kind", "scan", "about", "created"}
        said: dict[str, Any] = {"study": study.model_dump(include=fields)}
        if whole:
            said = {"format": FORMAT, "exported_at": now(), "program_version": __version__} | said
        entries = []
        for place, run in enumerate(runs):
            entries += self._entries(run, runs[place + 1 :], whole)
        entries.sort(key=lambda e: e.pop("_order"), reverse=True)
        return said | {
            "shown": self._store.shown(study_id),
            "entries": entries,
            "unlisted_runs": self._store.unlisted_runs(study_id),
        }

    def _entries(self, run: Study, earlier: list[Study], whole: bool) -> list[dict[str, Any]]:
        """A run, and each version of agents in it. ``earlier``: the runs before it."""
        try:
            out = self._results.out(run)
        except NoResult:  # it waits, or ended before the pipeline did
            out = None
        remarks = self._remarks.of(*run.key)
        making = self._results.how_made(run)
        making.pop("agent_versions")
        if not whole:
            making.pop("record")
        began = _moment(run.started or run.queued or run.created)
        entry = {
            "kind": "run",
            "run": run.run_number,
            "version": None,
            "at": run.finished or run.started or run.queued or run.created,
            "_order": (began, run.run_number, 0),
            "state": run.state,
            "error": run.error,
            "queued": run.queued,
            "started": run.started,
            "finished": run.finished,
            "has_3d_model": bool((run.result or {}).get("has_3d_model")),
            "counts": (run.result or {}).get("counts", []),
            "bytes": self._store.run_bytes(*run.key),
            "recipe": describe(run.recipe, full=whole),
            "making": making,
            "settings": self._settings(run, earlier),
            "beside": self._beside_run(run, out, earlier, whole),
            "remarks": _dumped(r for r in remarks if r.version is None),
        }
        if out is None:
            return [entry]
        return [entry, *self._versions(run, out, began, remarks, whole)]

    def _settings(self, run: Study, earlier: list[Study]) -> dict[str, Any] | None:
        """What was made differently than in the run before, whatever became of the two."""
        for other in earlier:
            try:
                found = how_made(self._results.out(other), self._results.out(run))
            except (NoResult, HashMismatch, OSError, ValueError):  # damaged, or a later program's
                continue
            if found is not None:
                return {"run": other.run_number, **found.model_dump(mode="json")}
        return None

    def _beside_run(
        self, run: Study, out: Path | None, earlier: list[Study], whole: bool
    ) -> dict[str, Any] | None:
        """The last run before it that it can be measured against."""
        if out is None or not (out / REPORT_NAME).is_file():
            return None
        for other in earlier:
            try:
                there = (self._results.out(other) / REPORT_NAME).is_file()
            except NoResult:
                continue
            if there:
                return self._beside(run, Pick(other.run_number, None), None, whole)
        return None

    def _beside(self, run: Study, one: Pick, version: int | None, whole: bool) -> dict[str, Any]:
        found = self._comparisons.kept(run.id, one, Pick(run.run_number, version))
        if found is not None and not whole:
            found = summary(found)
        return {"run": one.run, "version": one.version, "measured": found}

    def _versions(
        self, run: Study, out: Path, began: datetime, remarks: list[Remark], whole: bool
    ) -> list[dict[str, Any]]:
        known = {v["version"]: v for v in self._results.agent_versions(run)}
        entries, before, told_before = [], None, None
        for number in version_folders(out):
            own = known.get(number)
            entry: dict[str, Any] = {
                "kind": "version",
                "run": run.run_number,
                "version": number,
                "readable": own is not None,  # damaged, or written by a later program
                "at": None,
                "_order": (began, run.run_number, number),
                "remarks": _dumped(r for r in remarks if r.version == number),
            }
            if own is not None:
                written = datetime.fromtimestamp((own["handed_in"] or own)["written"], UTC)
                entry["at"] = written.isoformat(timespec="seconds")
                # Files that were copied may have lost their time; a version is never older
                # than its run.
                entry["_order"] = (max(began, written), run.run_number, number)
                told = _told(own)
                left_out = () if whole else ("parts", "modelled_with", "audited_with")
                entry |= {k: v for k, v in own.items() if k not in (*left_out, "version")}
                entry["same_instructions"] = told == told_before if told and told_before else None
                entry["beside"] = self._beside(run, Pick(run.run_number, before), number, whole)
                before, told_before = number, told
            entries.append(entry)
        return entries


def _dumped(remarks: Any) -> list[dict[str, Any]]:
    return [r.model_dump() for r in remarks]


def _moment(iso: str) -> datetime:
    found = datetime.fromisoformat(iso)
    return found if found.tzinfo else found.replace(tzinfo=UTC)


def _told(version: dict[str, Any]) -> set[str]:
    """Hashes of the system prompts and skills that its modellers were given."""
    given = version["modelled_with"]
    prompts = {w["instructions_sha256"] for w in given} - {None}
    return prompts | {sha for w in given for sha in w["skills"].values()}


def summary(found: dict[str, Any]) -> dict[str, Any]:
    """A kept comparison in the few figures that fit into a line: how many surfaces were measured,
    how many are the same, and where the largest distance is. Never which side is better."""
    agents = found["agents"]
    if agents is None:
        rows = [(s["name"], None, s["surfaces"]) for s in found["structures"]]
        only = {side: sum(s[side] is None for s in found["structures"]) for side in ("a", "b")}
        only = {"only_a": only["b"], "only_b": only["a"]}
    else:
        both = found["a"]["version"] is not None and found["b"]["version"] is not None
        side = "a" if found["a"]["version"] is not None else "b"
        rows = [
            (p["name"], p["part"], p["between"] if both else p["from_measured"][side])
            for p in agents["parts"]
        ]
        only = {"only_a": None, "only_b": None}
    measured = [(name, part, s) for name, part, s in rows if s is not None]
    apart = [r for r in measured if not r[2]["identical"]]
    largest = max(apart, key=lambda r: r[2]["p95_mm"], default=None)
    return {
        "a": found["a"],
        "b": found["b"],
        "compared_at": found["compared_at"],
        "measured": len(measured),
        "identical": len(measured) - len(apart),
        **only,
        "largest": largest
        and {
            "name": largest[0],
            "part": largest[1],
            "p95_mm": largest[2]["p95_mm"],
            "max_mm": largest[2]["max_mm"],
        },
    }


__all__ = ["History", "summary"]
