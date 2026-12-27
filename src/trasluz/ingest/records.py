"""What ingest writes: technical facts only.

These models are the whitelist. They have no field for a name, an identifier, a date, a UID, a
file name or a free-text description, and they refuse unknown fields.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..core.gates import GateResult, Outcome
from ..core.structures import Tier

SCHEMA_VERSION = "0.1"

Orientation = Literal["axial", "coronal", "sagittal", "oblique"]
Unknown = Literal["unknown"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StackRecord(_Model):
    """One candidate volume. ``usable`` is False when a hard check of gate 1 failed."""

    stack_id: str = Field(description="Generated name, for example 's03-1': series 3, stack 1.")
    usable: bool
    n_slices: int
    shape: tuple[int, int, int] | None = Field(default=None, description="Columns, rows, slices.")
    voxel_size_mm: tuple[float, float, float] | None = None
    largest_voxel_side_mm: float | None = None
    slice_axis: int | None = Field(
        default=None, description="Index axis the slices were stacked along."
    )
    slice_spacing_mm: float | None = Field(default=None, description="From slice positions.")
    slice_thickness_mm: float | None = Field(default=None, description="As stated by the scanner.")
    affine_lps: list[list[float]] | None = Field(
        default=None, description="Voxel index to LPS millimetres."
    )
    orientation: Orientation | None = None
    angle_to_plane_deg: float | None = Field(
        default=None, description="Tilt away from the named plane."
    )
    scale_confirmed: bool = True
    tier_cap: Tier | None = Field(
        default=None, description="Best tier allowed whatever the voxel size."
    )
    value_units: Literal["HU", "arbitrary"] = "arbitrary"
    values_note: str | None = Field(default=None, description="What was done to the stored values.")
    volume_file: str | None = Field(default=None, description="Relative to the study record.")
    volume_sha256: str | None = None
    gates: list[GateResult] = Field(default_factory=list)

    @property
    def straight_from_scanner(self) -> bool:
        """Every image is marked ORIGINAL and none as derived or captured (decision 24)."""
        return any(g.check == "original_images" and g.outcome is Outcome.PASS for g in self.gates)


class SeriesRecord(_Model):
    series_id: str
    source: Literal["dicom", "nifti"]
    modality: str
    n_files: int
    n_frames: int
    encoding: Literal["classic", "multi-frame", "nifti"]
    transfer_syntax: str | None = None
    sha256: str = Field(description="Hash over the sorted hashes of the series' files.")
    study_index: int = Field(
        default=1, description="1 for the first study in the input, and so on."
    )
    frame_of_reference_index: int | None = Field(
        default=None, description="Equal numbers share coordinates."
    )
    sequence: str | None = Field(
        default=None, description="MR contrast class, by rules. None if unknown."
    )
    kernel: Unknown | None = Field(default=None, description="CT only. Not classified yet.")
    contrast_phase: Unknown | None = Field(default=None, description="CT only. Not classified yet.")
    contrast_agent: bool | None = None
    echo_time_ms: float | None = None
    repetition_time_ms: float | None = None
    inversion_time_ms: float | None = None
    spine: bool | None = Field(
        default=None, description="The coded body part says spine. None if not stated."
    )
    body_part: str | None = Field(
        default=None,
        description="The coded body part as one of the codes of trasluz.ingest.about.PARTS. None "
        "if it is not stated or not in that table: what a person typed is never passed on.",
    )
    localizer: bool = False
    reformat: bool = False
    secondary_capture: bool = False
    stacks: list[StackRecord] = Field(default_factory=list)


class StudyRecord(_Model):
    schema_version: str = SCHEMA_VERSION
    pipeline_version: str
    readers: dict[str, str] = Field(description="Library name to version.")
    n_files_seen: int
    skipped: dict[str, int] = Field(default_factory=dict, description="Reason to number of files.")
    study_gates: list[GateResult] = Field(default_factory=list)
    series: list[SeriesRecord] = Field(default_factory=list)

    def stacks(self) -> list[tuple[SeriesRecord, StackRecord]]:
        return [(s, k) for s in self.series for k in s.stacks]

    def stack(self, stack_id: str) -> tuple[SeriesRecord, StackRecord]:
        for s, k in self.stacks():
            if k.stack_id == stack_id:
                return s, k
        raise KeyError(stack_id)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> StudyRecord:
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))
