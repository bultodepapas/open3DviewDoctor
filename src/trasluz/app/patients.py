"""The patients a professional sorts studies by: a label of the professional's own and an id.

    DIR/patients.json

A study names its patient by the id (``Study.patient``). Whoever looks at their own exams has no
patients: the pages then show every study, and the ids stay where they are. That is why changing how
the installation is used loses nothing.

A label is the person's own text, like the name of a study: it is not in the audit log.
"""

from __future__ import annotations

import json
import secrets
import threading
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from .files import now, read_json, write_private


class Patient(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    label: str
    created: str


class UnknownPatient(KeyError):
    pass


class Patients:
    def __init__(self, path: Path):
        self._path = path
        self._lock = threading.Lock()
        kept = (read_json(path) or {}).get("patients", [])
        self._patients = {p.id: p for p in map(Patient.model_validate, kept)}

    def all(self) -> list[Patient]:
        with self._lock:
            return sorted(self._patients.values(), key=lambda p: (p.label.casefold(), p.created))

    def get(self, patient_id: str) -> Patient:
        with self._lock:
            found = self._patients.get(patient_id)
        if found is None:
            raise UnknownPatient(patient_id)
        return found

    def add(self, label: str) -> Patient:
        return self._keep(Patient(id=secrets.token_hex(8), label=label, created=now()))

    def rename(self, patient_id: str, label: str) -> Patient:
        return self._keep(self.get(patient_id).model_copy(update={"label": label}))

    def _keep(self, patient: Patient) -> Patient:
        with self._lock:
            self._save({**self._patients, patient.id: patient})
        return patient

    def delete(self, patient_id: str) -> None:
        """The label only. What becomes of the studies is decided before (server.py)."""
        self.get(patient_id)
        with self._lock:
            self._save({k: p for k, p in self._patients.items() if k != patient_id})

    def _save(self, patients: dict[str, Patient]) -> None:
        said = {"patients": [p.model_dump() for p in patients.values()]}
        write_private(self._path, json.dumps(said, ensure_ascii=False, indent=1) + "\n")
        self._patients = patients
