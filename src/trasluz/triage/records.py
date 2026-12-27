"""The triage record: which stack to use, how good the result can be, and why."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..core.structures import Tier

SCHEMA_VERSION = "0.1"

Role = Literal["primary", "fusion", "alternative", "rejected"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Candidate(_Model):
    stack_id: str
    role: Role = Field(
        description="'fusion' shares coordinates with the primary; 'alternative' is usable on its own."
    )
    best_tier: Tier | None = Field(
        default=None, description="None when no 3D model can be built from it."
    )
    to_scale: bool = True
    score: float = Field(
        default=0.0, description="Ranking within this study only. Not a quality measure."
    )
    points: dict[str, float] = Field(default_factory=dict, description="How the score adds up.")
    reason: str = Field(description="One plain sentence.")


class TriageRecord(_Model):
    schema_version: str = SCHEMA_VERSION
    primary: str | None = None
    fusion: list[str] = Field(default_factory=list)
    best_possible_tier: Tier | None = None
    to_scale: bool = True
    reason: str
    candidates: list[Candidate] = Field(
        default_factory=list, description="Best first, rejected last."
    )
    n_objects_without_image: int = 0

    def candidate(self, stack_id: str) -> Candidate:
        for c in self.candidates:
            if c.stack_id == stack_id:
                return c
        raise KeyError(stack_id)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> TriageRecord:
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))
