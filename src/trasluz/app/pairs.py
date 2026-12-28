"""Pictures of two entries of a history side by side: two runs, a run and an AI version, or two
versions, and how far apart their surfaces are (studio/templates/compare.py).

    DIR/studies/<id>/pairs/<n>/pair.json      what was asked for
    DIR/studies/<id>/pairs/<n>/job.json       the checked job, which the worker renders
    DIR/studies/<id>/pairs/<n>/renders/       the picture and the renderer's record

A person orders one on the history page. The program that draws also works out the distances, from
the two files; nothing here measures or judges. A picture is offered only while both of its sides are
as they were, and only if the renderer recorded that no surface moved.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from trasluz.core.hashing import HashMismatch
from trasluz.modeler.merge import AgentModel
from trasluz.run import GLB_NAME
from trasluz.tools import pictures, schemas

from .comparing import ComparisonRefused, Pick, key_of
from .files import now, private_folder, read_json, write_private
from .job import PAIRS as FOLDER
from .made import version_folders
from .results import NoResult, Results
from .store import Store, UnknownStudy

PAIR = "pair.json"
_JOB = "job.json"


class Pairs:
    def __init__(self, store: Store, results: Results):
        self._store = store
        self._results = results

    def order(self, study_id: str, a: Pick, b: Pick, view: str, language: str) -> dict[str, Any]:
        """The picture of these two from this side: one that is there, or a new order for it."""
        if a.handed_in or b.handed_in:
            raise ComparisonRefused("malformed")
        if a == b:
            raise ComparisonRefused("same_twice")
        asked = {"a": str(a), "b": str(b), "view": view, "language": language}
        for pair in self.all(study_id):
            if pair["state"] != "failed" and all(pair[k] == v for k, v in asked.items()):
                return pair
        outs = [self._out(study_id, pick) for pick in (a, b)]
        sides = [self._files(out, pick) for out, pick in zip(outs, (a, b), strict=True)]
        top = private_folder(self._store.folder(study_id) / FOLDER)
        with self._store.lock:
            number = max((int(p.name) for p in top.iterdir() if p.name.isdecimal()), default=0) + 1
            folder = private_folder(top / str(number))
        try:
            job = schemas.CompareJob(
                out_dir=str(folder / "renders"), views=[view], language=language,  # type: ignore[arg-type]
                **sides[0], **{f"other_{k}": v for k, v in sides[1].items()},
            )  # fmt: skip
            path = folder / _JOB
            # Under another name until it is checked: the worker takes what is called a job.
            checked = folder / "unchecked.json"
            write_private(checked, job.model_dump_json(exclude_none=True) + "\n")
            pictures.accept(checked)
            said = asked | {"key": key_of(outs, (a, b)), "created": now()}
            write_private(folder / PAIR, json.dumps(said) + "\n")
            checked.rename(path)
        except (ValidationError, pictures.JobRefused):
            shutil.rmtree(folder, ignore_errors=True)
            raise ComparisonRefused("malformed") from None
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return self._pair(folder, said)

    def all(self, study_id: str) -> list[dict[str, Any]]:
        """Every picture whose two sides are still as they were, the newest first."""
        found = []
        for folder in self._folders(study_id):
            said = read_json(folder / PAIR)
            if said is not None and self._holds(study_id, said):
                found.append(self._pair(folder, said))
        return sorted(found, key=lambda p: -p["number"])

    def picture(self, study_id: str, number: int) -> Path:
        for pair in self.all(study_id):
            if pair["number"] == number and pair["state"] == "made":
                folder = self._store.folder(study_id) / FOLDER / str(number)
                return folder / "renders" / f"{pair['view']}.png"
        raise NoResult

    def forget(self, study_id: str, run: int) -> None:
        """After a run was deleted: its pictures beside others go too."""
        for folder in self._folders(study_id):
            said = read_json(folder / PAIR) or {}
            sides = [said.get("a", str(run)), said.get("b", str(run))]
            if run in (Pick.read(s).run for s in sides):
                shutil.rmtree(folder, ignore_errors=True)

    # -- one of them --------------------------------------------------------------------

    def _folders(self, study_id: str) -> list[Path]:
        top = self._store.folder(study_id) / FOLDER
        return [p for p in top.glob("[0-9]*") if p.name.isdecimal()] if top.is_dir() else []

    def _out(self, study_id: str, pick: Pick) -> Path:
        out = self._results.out(self._store.get(study_id, pick.run))
        if not (out / GLB_NAME).is_file():
            raise ComparisonRefused("no_model")
        if pick.version is not None and pick.version not in version_folders(out):
            raise NoResult
        return out

    def _files(self, out: Path, pick: Pick) -> dict[str, Any]:
        folder = record = None
        if pick.version is not None:
            folder = version_folders(out)[pick.version]
            try:
                record = AgentModel.load(folder)
            except (HashMismatch, OSError, ValueError):  # damaged, or written by a later program
                raise ComparisonRefused("not_comparable") from None
        return pictures.model_files(out, folder, record) | {
            "run": pick.run, "agent_version": pick.version,
        }  # fmt: skip

    def _holds(self, study_id: str, said: dict[str, Any]) -> bool:
        try:
            picks = Pick.read(said["a"]), Pick.read(said["b"])
            outs = [self._out(study_id, pick) for pick in picks]
            return key_of(outs, picks) == said["key"]
        except (ComparisonRefused, NoResult, UnknownStudy, KeyError):
            return False

    def _pair(self, folder: Path, said: dict[str, Any]) -> dict[str, Any]:
        shown = {k: said[k] for k in ("a", "b", "view", "language", "created")}
        return {"number": int(folder.name), "state": _state(folder, said["view"]), **shown}


def _state(folder: Path, view: str) -> str:
    """Whether the picture may be used: its record has to fit the order."""
    if (folder / pictures.FAILED_FILE).exists():
        return "failed"
    record = read_json(folder / "renders" / pictures.RENDER_RECORD)
    if record is None:
        return "queued"
    job = read_json(folder / _JOB) or {}
    same = ("template", "version", "model_sha256", "other_model_sha256")
    fits = all(k in job and record.get(k) == job[k] for k in same)
    still = all((record.get(k) or {}).get("unchanged") is True for k in ("geometry", "other_geometry"))
    return "made" if fits and still and (folder / "renders" / f"{view}.png").is_file() else "failed"


__all__ = ["Pairs"]
