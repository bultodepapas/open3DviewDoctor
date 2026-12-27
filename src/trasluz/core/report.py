"""The fidelity report: what was built, from what, and how far each part can be trusted.

The report is the only input of the explanation layer. It holds no patient
identifiers, no dates of the study and no free text taken from the images.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .gates import GateResult
from .structures import Side, State, Tier

SCHEMA_VERSION = "0.1"

NOTICE_EN = (
    "Research and educational use. This is not a medical device and it does not diagnose. "
    "It shows shapes found in the images; it says nothing about what was not assessed."
)
NOTICE_ES = (
    "Uso educativo y de investigación. No es un dispositivo médico y no diagnostica. "
    "Muestra formas halladas en las imágenes; no dice nada sobre lo que no se evaluó."
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceSeries(_Model):
    role: str = Field(description="What the series was used for, for example 'primary'.")
    modality: str
    n_files: int
    sha256: str = Field(description="Hash over the sorted hashes of the series' files.")
    orientation: Literal["axial", "coronal", "sagittal", "oblique"] | None = None
    sequence: str | None = Field(default=None, description="Contrast class decided by rules, for example 'T2'. Never free text.")


class Acquisition(_Model):
    modality: str
    shape: tuple[int, int, int]
    voxel_size_mm: tuple[float, float, float] = Field(description="Along the i, j and k axes of the grid.")
    slice_axis: int | None = Field(default=None, description="Index axis the slices were stacked along.")
    slice_spacing_mm: float | None = Field(default=None, description="Computed from slice positions, not from the thickness tag.")
    slice_thickness_mm: float | None = None
    largest_voxel_side_mm: float
    limits: list[str] = Field(default_factory=list, description="Acquisition facts that cap detail, in plain words.")


class ToolRecord(_Model):
    name: str
    version: str
    role: str
    licence: str | None = None
    commercial_use: bool | None = None
    checksum: str | None = None
    parameters: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class MeshFacts(_Model):
    """Gate 5 measurements for the mesh of one structure, against its mask."""

    n_points: int
    n_triangles: int
    watertight: bool
    mask_volume_mm3: float
    mesh_volume_mm3: float
    volume_change_pct: float
    deviation_p95_mm: float | None = None
    deviation_max_mm: float | None = None


class StructureReport(_Model):
    key: str
    label: int
    snomed_code: str | None = None
    clinical_name: str
    name_en: str
    name_es: str
    side: Side | None = None
    tier: Tier
    state: State
    reasons: list[str] = Field(default_factory=list, description="Why the state is not 'consistent', one sentence each.")
    volume_mm3: float | None = Field(default=None, description="Voxel count times voxel volume, from the label map.")
    touches_scan_edge: bool | None = None
    mesh: MeshFacts | None = None
    gates: list[GateResult] = Field(default_factory=list)


class SignOff(_Model):
    reviewer: str
    signed_at: datetime


class FidelityReport(_Model):
    schema_version: str = SCHEMA_VERSION
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    pipeline_version: str
    notice_en: str = NOTICE_EN
    notice_es: str = NOTICE_ES
    source: list[SourceSeries]
    acquisition: Acquisition
    best_possible_tier: Tier
    tools: list[ToolRecord] = Field(default_factory=list)
    study_gates: list[GateResult] = Field(default_factory=list, description="Checks that cover the whole study.")
    structures: list[StructureReport] = Field(default_factory=list)
    not_assessed: list[str] = Field(default_factory=list, description="What this model says nothing about.")
    sign_off: SignOff | None = Field(default=None, description="Gate 7. None means nobody has reviewed the contour overlay.")

    def structure(self, key: str) -> StructureReport:
        for s in self.structures:
            if s.key == key:
                return s
        raise KeyError(key)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> FidelityReport:
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))
