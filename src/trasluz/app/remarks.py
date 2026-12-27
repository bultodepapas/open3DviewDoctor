"""What people wrote about a run, or about a version that an agent handed in for it.

    DIR/studies/<id>/remarks.json

Any number of them, each with its date and who wrote it: the person at the page, or the developer,
who looks at results from outside and posts through the same address. They are somebody's own words,
like the name and the note of a study (store.py): shown on the page and in the download of the
history, and not in the audit log, not in the workspace of the tool layer, not sent to a provider.

A file of its own beside the record of the study: the queue rewrites that record all the time, and
an older version of the program, which knows no remarks, would drop them from it.
"""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .files import now, write_private
from .store import Store

FILE = "remarks.json"
Writer = Literal["person", "developer"]


class Remark(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    run: int = Field(description="Number of the run.")
    version: int | None = Field(
        default=None, description="Of an agent's version of that run. None: about the run itself."
    )
    by: Writer = "person"
    label: str | None = Field(default=None, description="For example the name of an experiment.")
    text: str
    created: str
    edited: str | None = None


class UnknownRemark(KeyError):
    pass


class Remarks:
    def __init__(self, store: Store):
        self._store = store
        self._kept: dict[str, list[Remark]] = {}

    def of(self, study_id: str, run: int | None = None) -> list[Remark]:
        """The oldest first. ``run``: of that run with its versions only."""
        with self._store.lock:
            if study_id not in self._kept:
                self._kept[study_id] = self._read(study_id)
            return [r for r in self._kept[study_id] if run in (None, r.run)]

    def _read(self, study_id: str) -> list[Remark]:
        path = self._path(study_id)
        if not path.is_file():
            return []
        try:
            said = json.loads(path.read_text(encoding="utf-8"))["remarks"]
            return [Remark.model_validate(r) for r in said]
        except (ValueError, TypeError, KeyError):
            # Damaged: put aside, so that the next remark does not write over it.
            path.rename(path.with_name(f"remarks-unreadable-{secrets.token_hex(3)}.json"))
            return []

    def _path(self, study_id: str) -> Path:
        return self._store.folder(study_id) / FILE

    def add(
        self,
        study_id: str,
        run: int,
        version: int | None,
        text: str,
        *,
        by: Writer = "person",
        label: str | None = None,
    ) -> Remark:
        new = Remark(
            id=secrets.token_hex(6),
            run=run,
            version=version,
            by=by,
            label=label,
            text=text,
            created=now(),
        )
        with self._store.lock:
            self._store.get(study_id, run)  # it may have been deleted a moment ago
            self._save(study_id, [*self.of(study_id), new])
        return new

    def change(self, study_id: str, remark_id: str, **said: str | None) -> Remark:
        """``said``: ``text``, ``label`` or both. Who wrote it, when, and about what stay."""
        with self._store.lock:
            before = self._find(study_id, remark_id)
            after = before.model_copy(update={**said, "edited": now()})
            self._save(study_id, [after if r is before else r for r in self.of(study_id)])
        return after

    def delete(self, study_id: str, remark_id: str) -> Remark:
        with self._store.lock:
            gone = self._find(study_id, remark_id)
            self._save(study_id, [r for r in self.of(study_id) if r is not gone])
        return gone

    def _find(self, study_id: str, remark_id: str) -> Remark:
        for remark in self.of(study_id):
            if remark.id == remark_id:
                return remark
        raise UnknownRemark(remark_id)

    def _save(self, study_id: str, remarks: list[Remark]) -> None:
        said = {"remarks": [r.model_dump() for r in remarks]}
        text = json.dumps(said, ensure_ascii=False, indent=1) + "\n"
        write_private(self._path(study_id), text)
        self._kept[study_id] = remarks

    def forget_deleted(self, study_id: str) -> None:
        """Removes those about runs that a person deleted, also after a service that ended in
        the middle of it. Those about a run that is missing for another reason stay."""
        with self._store.lock:
            gone = set(self._store.deleted_runs(study_id))
            left = [r for r in self.of(study_id) if r.run not in gone]
            if len(left) != len(self.of(study_id)):
                self._save(study_id, left)

    def forget(self, study_id: str) -> None:
        """After a study was deleted, and its folder with it."""
        with self._store.lock:
            self._kept.pop(study_id, None)


__all__ = ["Remark", "Remarks", "UnknownRemark"]
