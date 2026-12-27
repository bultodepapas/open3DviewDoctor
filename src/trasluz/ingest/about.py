"""What a study is, for the person who has to tell ten of them apart: kind of scan, body part, date.

This is not part of the technical record. ``StudyRecord`` has no date on purpose, because it lies in
the run folder, from which an assistant gets its facts. What is read here goes to the caller alone,
who keeps it apart from the run.

Four coded tags are read and nothing else. A body part that is not in the table below is left out,
never passed on: the tag is meant for codes, but some devices let people type into it. Free text
(StudyDescription, SeriesDescription) is not read, because it can name a disease.
"""

from __future__ import annotations

import re
import tempfile
import unicodedata
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pydicom
from pydantic import BaseModel, ConfigDict, Field

from .discover import DEFAULT_LIMITS, Limits, discover
from .quiet import quiet_dicom

_TAGS = ["Modality", "BodyPartExamined", "StudyDate", "SeriesInstanceUID", "Rows", "Columns"]

#: Modality codes of the standard to the kinds a person knows. The rest is not named.
_KINDS = {
    "CT": "CT", "MR": "MR", "CR": "XR", "DX": "XR", "RF": "XR", "XA": "XR", "MG": "MG",
    "US": "US", "PT": "PT", "NM": "NM",
}  # fmt: skip

#: Our code to the ways devices write it, without spaces and signs, in English and in Spanish.
_PARTS = {
    "head": "HEAD SKULL BRAIN CABEZA CRANEO CEREBRO HEADBRAIN",
    "face": "FACE SINUS SINUSES PARANASALSINUS ORBIT ORBITS JAW MANDIBLE MAXILLA TMJ CARA",
    "neck": "NECK CUELLO SOFTTISSUENECK",
    "head_neck": "HEADNECK HEADANDNECK",
    "chest": "CHEST THORAX TORAX LUNG LUNGS RIB RIBS STERNUM PULMON",
    "heart": "HEART CARDIAC CORONARY CORONARYARTERY CORAZON",
    "breast": "BREAST MAMA",
    "abdomen": "ABDOMEN LIVER KIDNEY PANCREAS HIGADO RINON",
    "pelvis": "PELVIS PROSTATE UTERUS BLADDER PELVICO",
    "abdomen_pelvis": "ABDOMENPELVIS ABDOMENANDPELVIS ABDPELV ABDPELVIS ABDOMENYPELVIS",
    "chest_abdomen": "CHESTABDOMEN CHESTANDABDOMEN THORAXABDOMEN",
    "trunk": "CHESTABDPELVIS CHESTABDOMENPELVIS CHESTABDPELV TRUNK THORAXABDOMENPELVIS",
    "whole_body": "WHOLEBODY",
    "spine": "SPINE WHOLESPINE COLUMNA COLUMNAVERTEBRAL",
    "spine_neck": "CSPINE CERVICALSPINE SPINECERVICAL COLUMNACERVICAL",
    "spine_chest": "TSPINE THORACICSPINE DORSALSPINE COLUMNADORSAL COLUMNATORACICA",
    "spine_low": "LSPINE LUMBARSPINE SPINELUMBAR LSSPINE LUMBOSACRALSPINE TLSPINE "
    "COLUMNALUMBAR COLUMNALUMBOSACRA",
    "sacrum": "SSPINE SACRUM COCCYX SIJOINT SACROILIACJOINT SACRO",
    "shoulder": "SHOULDER CLAVICLE SCAPULA HOMBRO",
    "arm": "ARM UPPERARM HUMERUS FOREARM RADIUSULNA UPPEREXTREMITY BRAZO ANTEBRAZO",
    "elbow": "ELBOW CODO",
    "wrist": "WRIST MUNECA",
    "hand": "HAND FINGER THUMB MANO",
    "hip": "HIP HIPS CADERA",
    "leg": "LEG LOWERLEG THIGH FEMUR TIBIAFIBULA LOWEREXTREMITY PIERNA MUSLO",
    "knee": "KNEE KNEES PATELLA RODILLA",
    "ankle": "ANKLE TOBILLO",
    "foot": "FOOT FEET TOE CALCANEUS PIE",
}
_PART_OF = {written: code for code, all_ in _PARTS.items() for written in all_.split()}
PARTS = tuple(_PARTS)
KINDS = tuple(dict.fromkeys(_KINDS.values()))


class StudyAbout(BaseModel):
    """Codes only; whoever shows them has the words. What the files do not say stays empty."""

    model_config = ConfigDict(extra="forbid")

    kinds: list[str] = Field(default_factory=list, description="Most images first.")
    parts: list[str] = Field(default_factory=list, description="Most images first.")
    date: str | None = Field(default=None, description="Of the exam, as YYYY-MM-DD.")
    series: int = Field(default=0, description="Series with images.")


def describe_study(source: str | Path, limits: Limits = DEFAULT_LIMITS) -> StudyAbout:
    """Reads the headers of a folder, a ZIP or a file, with the checks of :func:`discover`.

    Raises :class:`IngestError` as ingest does when the input as a whole is refused.
    """
    kinds: Counter[str] = Counter()
    parts: Counter[str] = Counter()
    dates: Counter[str] = Counter()
    series: set[str] = set()
    with tempfile.TemporaryDirectory(prefix="trasluz-about-") as tmp:
        for file in discover(source, tmp, limits).files:
            if file.kind == "nifti":  # says nothing about itself
                series.add(file.sha256)
                continue
            said = _header(file.path)
            if said is None:
                continue
            series.add(said["SeriesInstanceUID"])
            kinds.update(_known(_KINDS.get(said["Modality"].strip().upper())))
            parts.update(_known(_PART_OF.get(_letters(said["BodyPartExamined"]))))
            dates.update(_known(_date(said["StudyDate"])))
    return StudyAbout(
        kinds=[k for k, _ in kinds.most_common()],
        parts=[p for p, _ in parts.most_common()],
        date=dates.most_common(1)[0][0] if dates else None,
        series=len(series),
    )


def _header(path: Path) -> dict[str, str] | None:
    """The coded tags of one image. None: not an image, or not readable."""
    try:
        with quiet_dicom():
            ds = pydicom.dcmread(path, force=True, specific_tags=_TAGS, stop_before_pixels=True)
            if not ds.get("Rows") or not ds.get("Columns"):
                return None
            return {name: str(ds.get(name, "") or "") for name in _TAGS[:4]}
    except Exception:  # noqa: BLE001 - as in ingest: a damaged header can raise anything
        return None


def _known(value: str | None) -> list[str]:
    return [value] if value else []


def _letters(text: str) -> str:
    return re.sub(r"[^A-Z]", "", unicodedata.normalize("NFKD", text.upper()))


def _date(text: str) -> str | None:
    """A whole date that can be one. Also the older form with dots."""
    digits = text.strip().replace(".", "")
    if not re.fullmatch(r"[0-9]{8}", digits):
        return None
    try:
        day = datetime.strptime(digits, "%Y%m%d").replace(tzinfo=UTC)
    except ValueError:
        return None
    possible = day.year >= 1900 and day <= datetime.now(UTC) + timedelta(days=1)
    return day.date().isoformat() if possible else None


__all__ = ["KINDS", "PARTS", "StudyAbout", "describe_study"]
