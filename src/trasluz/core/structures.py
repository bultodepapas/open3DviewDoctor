"""Tiers, states and the structure table.

Structures are identified by ``key`` (a stable name) and by SNOMED CT code,
never by the integer in a label map: segmentation models renumber their classes
between versions.
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Tier(str, Enum):
    """How far a structure can be traced to the source images. A is best."""

    A = "A"  # measured from the scan
    B = "B"  # measured, with gaps filled in
    C = "C"  # estimated from flat images
    D = "D"  # illustration, not this person's anatomy


_TIER_ORDER = {Tier.A: 0, Tier.B: 1, Tier.C: 2, Tier.D: 3}


def lowest_tier(*tiers: Tier) -> Tier:
    """The lowest tier wins: a structure takes the worst tier of any step that produced it."""
    if not tiers:
        raise ValueError("at least one tier is needed")
    return max(tiers, key=_TIER_ORDER.__getitem__)


class State(str, Enum):
    """What the user is told about a structure."""

    CONSISTENT = "consistent"  # consistent with the images: all checks passed
    CARE = "check_with_care"  # a named check raised a warning
    NOT_RELIABLE = "not_reliable"  # a hard gate failed, or the structure is cut off: not shown


Side = Literal["left", "right"]


class Structure(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: int = Field(gt=0, description="Integer in the label map. Valid for one label map only.")
    key: str = Field(description="Stable identifier, for example 'femur_left'.")
    snomed_code: str | None = None
    clinical_name: str
    name_en: str
    name_es: str
    side: Side | None = Field(default=None, description="The patient's side, when the structure is paired.")
    group: str | None = Field(default=None, description="Body system, for example 'bone' or 'organ'.")
    colour: tuple[int, int, int] = (200, 200, 200)
    model: str = Field(description="Name and version of the model that produced the label.")


class StructureTable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    structures: list[Structure]

    @model_validator(mode="after")
    def _unique(self) -> StructureTable:
        labels = [s.label for s in self.structures]
        keys = [s.key for s in self.structures]
        if len(set(labels)) != len(labels):
            raise ValueError("two structures share a label")
        if len(set(keys)) != len(keys):
            raise ValueError("two structures share a key")
        return self

    def by_key(self, key: str) -> Structure:
        for s in self.structures:
            if s.key == key:
                return s
        raise KeyError(key)

    def by_label(self, label: int) -> Structure:
        for s in self.structures:
            if s.label == label:
                return s
        raise KeyError(label)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> StructureTable:
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))
