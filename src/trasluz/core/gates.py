"""The result of one check, and how results combine into a state.

The seven gates are specified in docs/accuracy-and-verification.md:
1 geometry, 2 orientation, 3 anatomical rules, 4 independent second model,
5 mesh round trip, 6 geometry lock, 7 contour overlay and human sign-off.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .structures import State

GATE_NAMES = {
    1: "geometry",
    2: "orientation",
    3: "anatomical rules",
    4: "independent second model",
    5: "mesh round trip",
    6: "geometry lock",
    7: "contour overlay",
}


class Outcome(str, Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"
    NOT_RUN = "not_run"


Value = float | int | str | bool | None | list[float] | list[int] | list[str]


class GateResult(BaseModel):
    """One check. ``values`` holds what was measured, so a reader can see why."""

    model_config = ConfigDict(extra="forbid")

    gate: int = Field(ge=1, le=7)
    check: str = Field(description="Short identifier of the check, for example 'slice_spacing_uniform'.")
    kind: Literal["hard", "soft"]
    outcome: Outcome
    structure: str | None = Field(default=None, description="Structure key, or None when the check covers the study.")
    message: str = Field(description="One plain sentence. No diagnosis, no advice.")
    values: dict[str, Value] = Field(default_factory=dict)

    @property
    def stops_pipeline(self) -> bool:
        return self.kind == "hard" and self.outcome == Outcome.FAIL


class GateStop(RuntimeError):
    """A hard gate failed. The pipeline stops, or asks a human; it never auto-corrects."""

    def __init__(self, results: list[GateResult]):
        self.results = results
        super().__init__("; ".join(f"gate {r.gate} {r.check}: {r.message}" for r in results if r.stops_pipeline))


def derive_state(results: list[GateResult]) -> State:
    """Combine the checks that concern one structure into the state the user sees.

    A hard failure makes the structure not reliable. Any warning, or a soft
    failure, asks for care. A check that did not run never improves the state.
    """
    if any(r.kind == "hard" and r.outcome == Outcome.FAIL for r in results):
        return State.NOT_RELIABLE
    if any(r.outcome in (Outcome.WARN, Outcome.FAIL) for r in results):
        return State.CARE
    return State.CONSISTENT
