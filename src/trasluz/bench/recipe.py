"""What an agent may choose for one structure. Every field has a range; nothing else is open."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Recipe(BaseModel):
    """One way of making a surface. The default is what the pipeline does when it refines.

    A choice is offered only where a script can tell a good use from a bad one. Letting a
    structure grow or shrink as a whole to the image's edge (``balance`` of the refinement) is
    not offered: on the development cases it raised every edge number and the true error alike
    (experiments/agent-bench/README.md).
    """

    model_config = ConfigDict(extra="forbid")

    outline: Literal["model", "image"] = Field(
        default="image",
        description="'model': keep the outline of the segmentation model. 'image': move it to the "
        "edge that the image shows nearby.",
    )
    reach_mm: float = Field(
        default=1.5, ge=0.2, le=3.0, description="How far an outline may move from the model's."
    )
    edge: Literal["read", "brighter_outside", "darker_outside"] = Field(
        default="read",
        description="Which way the edge of this structure goes. 'read': from the neighbourhood.",
    )
    blur_px: float = Field(default=1.0, ge=0.3, le=3.0, description="Blur of the image, in pixels.")
    image_weight: float = Field(default=4.0, ge=0.0, le=12.0, description="Pull of the image.")
    stay_weight: float = Field(
        default=2.0, ge=0.0, le=12.0, description="Pull back to the model's outline."
    )
    together: float = Field(
        default=2.0, ge=0.0, le=12.0, description="How much neighbouring places move alike."
    )
    views: list[str] = Field(
        default_factory=list, max_length=3,
        description="Other series that say how the shape goes between the slices. A series "
        "that is not listed has no part in the result and can judge it.",
    )  # fmt: skip
    between: Literal["home_first", "every_series"] = Field(
        default="home_first",
        description="How the series in 'views' enter between the slices. 'home_first': the home "
        "series decides, and another series only where it predicts hidden slices better. "
        "'every_series': each series decides near its own slices, where it is sharp; the home "
        "series keeps its own slices exactly.",
    )
    smooth: int = Field(default=15, ge=0, le=60, description="Smoothing steps of the surface.")

    def short(self) -> str:
        """The choices that differ from the default, for a table."""
        base = Recipe().model_dump()
        mine = {k: v for k, v in self.model_dump().items() if v != base[k]}
        return ", ".join(f"{k}={v}" for k, v in mine.items()) or "default"
