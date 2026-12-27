"""What a comparison of two runs holds. ``a`` and ``b`` are the runs in the order they were given."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.gates import Outcome
from trasluz.core.making import Machine, Setting
from trasluz.core.report import MeshFacts
from trasluz.core.structures import State, Tier
from trasluz.modeler.records import Worker

SCHEMA_VERSION = "0.2"
In = Literal["both", "a", "b"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunSide(_Model):
    """One of the two runs. No path: a comparison may be kept somewhere else."""

    run_id: str | None = Field(description="None: made before runs recorded how they were made.")
    recipe_sha256: str | None
    status: str
    reported_at: datetime
    program_version: str
    states: dict[State, int]
    seconds: dict[str, float] = Field(description="Per stage, measured on ``machine``.")
    machine: Machine | None


class Difference(_Model):
    field: str
    a: Setting = None
    b: Setting = None
    present_in: In = Field(default="both", description="Which run recorded the field at all.")


class HowMade(_Model):
    taken_from: Literal["making", "report"] = Field(
        description="'report': at least one run has no record of its making, so only what the "
        "fidelity reports say about the program and its tools was compared."
    )
    same_recipe: bool | None = Field(description="None: not known, a record is missing.")
    differences: list[Difference]


class SurfaceDistance(_Model):
    """From one surface to the other, in mm. Mean and 95th percentile are weighted by area."""

    mean_mm: float
    p95_mm: float
    max_mm: float


class Surfaces(_Model):
    identical: bool = Field(description="The same points and triangles; nothing was measured.")
    a_to_b: SurfaceDistance
    b_to_a: SurfaceDistance

    @property
    def larger(self) -> SurfaceDistance:
        """Of the two directions, figure by figure, as gate 5 states it."""
        one, two = self.a_to_b, self.b_to_a
        return SurfaceDistance(
            mean_mm=max(one.mean_mm, two.mean_mm),
            p95_mm=max(one.p95_mm, two.p95_mm),
            max_mm=max(one.max_mm, two.max_mm),
        )


class StructureSide(_Model):
    state: State
    tier: Tier
    volume_mm3: float | None = Field(description="From the label map, as in the report.")
    round_trip: MeshFacts | None = Field(description="Gate 5: the run's mesh against its own mask.")


class CheckDiffers(_Model):
    gate: int
    check: str
    a: list[Outcome] = Field(description="Empty: the run has no such check.")
    b: list[Outcome]


class StructureCompared(_Model):
    key: str
    present_in: In
    a: StructureSide | None
    b: StructureSide | None
    volume_difference_mm3: float | None = Field(default=None, description="b minus a.")
    volume_difference_pct: float | None = Field(default=None, description="Of the volume in a.")
    surfaces: Surfaces | None = Field(
        default=None, description="Between the display meshes. None: not in both runs."
    )
    checks: list[CheckDiffers] = Field(
        default_factory=list, description="Checks of the structure whose outcome differs."
    )


class AgentPart(_Model):
    key: str
    part: str
    role: str
    decision: str
    tier: Tier | None
    state: State | None
    steps: int
    from_measured: Surfaces | None = Field(
        default=None,
        description="a: the measured surface of the same run, b: the agent's. None: the part is "
        "not used, or it is an addition with no measured surface of its own.",
    )


class AgentSide(_Model):
    """The version an agent made of one run's model."""

    made_by: str
    rules_version: str
    audit: str
    changed: bool
    of_this_model: bool = Field(
        description="False: it was made from another model than the one in the folder, so no "
        "distance to that model is stated."
    )
    counts: dict[str, int]
    parts: list[AgentPart]
    version: int | None = Field(
        default=None, description="Its number among the versions handed in for the run."
    )
    modellers: list[Worker] = Field(default_factory=list, description="Empty: not recorded.")
    auditors: list[Worker] = Field(default_factory=list)
    steps: int | None = Field(default=None, description="Results that were judged on the way.")
    steps_kept: int | None = None
    submission: int | None = None
    audit_rounds: int | None = None


class AgentDecision(_Model):
    """What a part counts as in each version. None: that version does not have the part."""

    key: str
    part: str
    a: str | None
    b: str | None


class AgentsCompared(_Model):
    a: AgentSide | None
    b: AgentSide | None
    decisions: list[AgentDecision]
    between: dict[str, Surfaces] = Field(
        default_factory=dict,
        description="If both runs have an agent's version: the distance between the two, for "
        "each structure whose surface an agent changed in at least one of them.",
    )


class Comparison(_Model):
    schema_version: str = SCHEMA_VERSION
    compared_at: datetime
    program_version: str = Field(description="Of the program that compared.")
    same_images: bool
    images_differ: str | None = Field(default=None, description="How, if they are not the same.")
    same_label_map: bool
    sample_side_mm: float = Field(
        description="Triangles with a longer side were divided before surfaces were sampled."
    )
    a: RunSide
    b: RunSide
    how_made: HowMade
    study_checks: list[CheckDiffers]
    structures: list[StructureCompared]
    agents: AgentsCompared | None = Field(
        default=None, description="None: neither run has an agent's version."
    )

    def structure(self, key: str) -> StructureCompared:
        for s in self.structures:
            if s.key == key:
                return s
        raise KeyError(key)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> Comparison:
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))
