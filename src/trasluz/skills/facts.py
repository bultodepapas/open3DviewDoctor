"""The technical facts that decide which skills an agent gets.

Nothing here is free text from a study, a model's guess, or a statement about a person.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.report import FidelityReport
from trasluz.core.structures import State
from trasluz.explain.phrases import Audience
from trasluz.ingest import StudyRecord
from trasluz.triage import TriageRecord

#: Series that hold no volume of the anatomy, by the DICOM code that ingest lets through.
Kind = Literal["CR", "DX", "MG", "US", "PT", "NM", "XA", "RF", "SC", "OT", "OTHER"]
#: What a person may say a scan covers. An enumeration, so that no free text gets in.
Region = Literal["chest", "abdomen_pelvis", "trunk", "head_neck", "brain", "spine", "limb"]
#: The two agents that work on a copy of a model: one makes it, another one objects.
Modelling = Literal["modeller", "auditor"]
KINDS: tuple[str, ...] = Kind.__args__  # type: ignore[attr-defined]
REGIONS: tuple[str, ...] = Region.__args__  # type: ignore[attr-defined]

_TASK_KIND = {"total": "CT", "total_mr": "MR"}


class SkillFacts(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    modality: Literal["CT", "MR", "unknown"] | None = Field(
        default=None,
        description="Kind of the stack a model is built from. 'unknown': there is a volume, or a "
        "CT or MR series that cannot be used. None: the study holds neither.",
    )
    other_kinds: frozenset[Kind] = Field(
        default=frozenset(), description="Kinds of the series that are neither CT nor MR."
    )
    coded_spine: bool = Field(
        default=False, description="The scanner's coded body part says spine."
    )
    structures: dict[str, bool] | None = Field(
        default=None,
        description="Structure key to whether it lies whole inside the scan, for those the report "
        "does not reject. None before a model was built.",
    )
    region: Region | None = Field(default=None, description="Stated by a person, or None.")
    audience: Audience | None = None
    studio: bool = Field(default=False, description="Pictures or a video are wanted.")
    modelling: Modelling | None = Field(default=None, description="Shapes are to be worked on.")


def facts_from_records(
    study: StudyRecord,
    choice: TriageRecord,
    report: FidelityReport | None = None,
    *,
    task: str | None = None,
    stack_id: str | None = None,
    region: Region | None = None,
    audience: Audience | None = None,
    studio: bool = False,
    modelling: Modelling | None = None,
) -> SkillFacts:
    """The facts from what ingest, triage and the pipeline wrote about one study."""
    kinds = {s.modality for s in study.series}
    chosen = stack_id or choice.primary
    modality, spine = None, False
    if chosen is not None:
        series, _ = study.stack(chosen)
        modality = series.modality if series.modality in ("CT", "MR") else None
        modality = modality or _TASK_KIND.get(task or "", "unknown")
        spine = series.spine is True
    elif kinds & {"CT", "MR"} or any(s.source == "nifti" for s in study.series):
        modality = "unknown"
    structures = None
    if report is not None:
        structures = {
            s.key: s.touches_scan_edge is False
            for s in report.structures
            if s.state is not State.NOT_RELIABLE
        }
    return SkillFacts(
        modality=modality,
        other_kinds=frozenset(kinds & set(KINDS)),
        coded_spine=spine,
        structures=structures,
        region=region,
        audience=audience,
        studio=studio,
        modelling=modelling,
    )
