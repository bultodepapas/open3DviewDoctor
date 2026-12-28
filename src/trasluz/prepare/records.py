"""What was measured and what was filled in, per structure."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.volume import Volume


class HoldOut(BaseModel):
    """Measured slices were hidden and predicted from the others, once per reach."""

    model_config = ConfigDict(extra="forbid")

    result: Literal[
        "other_reach_predicts_better",
        "usual_reach_kept",
        "too_few_slices",
        "other_reach_not_accepted",
    ] = Field(
        description="other_reach_not_accepted: the test preferred another reach, but the surface "
        "it gave did not pass the comparison with the measured outlines (gate 5), so the usual "
        "reach is used."
    )
    hidden_slices: int = Field(description="Slices of the scan that could be predicted.")
    error_mm: dict[str, float] = Field(
        description="By reach: mean distance between the predicted and the measured outline. "
        "The gaps in this test are twice as wide as in the scan, so the numbers compare the "
        "reaches; they are not the accuracy of the model."
    )
    other_series_error_mm: float | None = Field(
        default=None,
        description="The same error at the reach that was chosen, when the shape between the "
        "slices came from other series of the study too. None: there was none here.",
    )


class StructureFill(BaseModel):
    """Lengths are along the normal of the slices, in millimetres."""

    model_config = ConfigDict(extra="forbid")

    label: int
    measured_slices: int = Field(description="Slices of the scan that hold an outline.")
    extent_mm: float = Field(description="From the first to the last output slice with this label.")
    filled_mm: float = Field(
        description="Length of the output slices with this label that are not measured slices."
    )
    beyond_outer_outlines_mm: tuple[float, float] = Field(
        description="How far the surface goes past the first and the last measured outline."
    )
    cut_by_scan: bool = Field(description="An outline lies on the first or last slice of the scan.")
    reach_intervals: float | None = Field(
        default=None,
        description="How far the distance to an outline counts between slices, in slice "
        "intervals. None: slices were repeated, or the record predates the field.",
    )
    hold_out: HoldOut | None = Field(
        default=None, description="The test that chose the reach. None: it was not chosen."
    )
    other_series: bool = Field(
        default=False,
        description="Between the slices the shape comes from other series too, because with them "
        "the hidden slices were predicted better.",
    )
    model_between: bool = Field(
        default=False,
        description="Between the slices the shape comes from the segmentation model's own finer "
        "map. That is the model's reading, not a measurement, and no slice could test it.",
    )
    model_as_is: bool = Field(
        default=False,
        description="With model_between: that map was taken as it is between the slices, not only "
        "how it departs from what the slices predict.",
    )
    volume_mm3: float
    volume_change_pct: float = Field(
        description="Against repeating each slice (nearest). Report volumes from the label map "
        "before interpolation: narrow structures lose volume here."
    )


class InterpolationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "0.4"
    method: str
    slice_axis: int = Field(description="Index axis along which slices were added.")
    slice_interval_mm: float = Field(description="Between measured slices, along their normal.")
    output_interval_mm: float
    subdivisions: int = Field(description="Output slices per measured slice. Always odd.")
    measured_output_slices: list[int] = Field(
        description="Output indices, along slice_axis, that are slices of the scan."
    )
    structures: list[StructureFill]

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> InterpolationRecord:
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


@dataclass(frozen=True)
class SideView:
    """What another series of the study shows, on the grid the interpolation gives back."""

    labels: Volume
    outline: Volume
    """How far each voxel is from the outline next to it, in mm."""
    weight: Volume
    """0 to 1: how much this series knows there; 0 where it has no images."""


@dataclass(frozen=True)
class Interpolated:
    volume: Volume
    record: InterpolationRecord
    outline: Volume | None = None
    """How far each voxel is from the outline next to it, in mm. Not always asked for."""
