"""What an agent may do in a workspace. The operator writes it; the agent never sees or sets it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ToolName = Literal[
    "list_studies",
    "list_series",
    "build_model",
    "get_report",
    "describe_structure",
    "render_view",
    "explain_request",
    "explain_submit",
]
DataLevel = Literal["L0", "L1"]
DataClass = Literal["synthetic", "public", "personal"]
_LEVELS = ("L0", "L1")


class Policy(BaseModel):
    """The defaults let nothing about a study out: level L0, and no personal study is offered.

    An agent's provider receives every tool result, so ``data_level`` "L1" is the operator's
    consent to send structured facts to whoever runs that agent.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    data_level: DataLevel = "L0"
    data_classes: tuple[DataClass, ...] = ("synthetic", "public")
    enabled: tuple[ToolName, ...] = ToolName.__args__  # type: ignore[attr-defined]
    preapproved: tuple[ToolName, ...] = Field(
        default=(), description="Standing approval by the operator for tools that need one."
    )
    max_calls: int = Field(default=80, ge=1, description="Per session, refused calls included.")
    max_builds: int = Field(default=5, ge=0, description="Pipeline runs started per session.")

    def allows(self, tool: str, level: DataLevel) -> bool:
        return tool in self.enabled and _LEVELS.index(level) <= _LEVELS.index(self.data_level)


@dataclass(frozen=True)
class ApprovalRequest:
    """What a person decides on. ``subject`` is for that person only: it may hold a path."""

    approval_id: str
    tool: str
    arguments: dict[str, Any]
    session: str
    caller: str
    subject: str


Approver = Callable[[ApprovalRequest], bool]


def deny(_: ApprovalRequest) -> bool:
    """The default: nobody is there to approve, so the answer is no."""
    return False
