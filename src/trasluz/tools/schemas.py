"""Inputs and outputs of the tools. JSON Schemas are generated from these models.

The outputs are the whitelist: no field holds a path, a file name, a key, a hash of an image, a
date or text from the study.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.structures import Tier
from trasluz.explain import ExplainResponse, Facts, Violation
from trasluz.explain.phrases import Audience, Language
from trasluz.explain.render import SegmentSpec

from .reasons import Reason

#: The open tasks (trasluz.segment.totalseg.OPEN_TASKS; a test keeps the two equal).
Task = Literal["total", "total_mr"]
#: The views of studio/templates/still.py (a test keeps the two equal).
View = Literal["anterior", "posterior", "left", "right", "superior", "inferior"]

StudyId = Annotated[str, Field(pattern=r"^st_[0-9a-f]{16}$", description="From list_studies.")]
ReportId = Annotated[str, Field(pattern=r"^rp_[0-9a-f]{16}$", description="From build_model.")]
ExchangeId = Annotated[
    str, Field(pattern=r"^ex_[0-9a-f]{16}$", description="From explain_request.")
]
StackId = Annotated[
    str, Field(pattern=r"^s\d{2,4}-\d{1,4}$", description="From list_series, for example 's01-1'.")
]
StructureId = Annotated[
    str, Field(pattern=r"^s\d{1,4}$", description="From get_report, for example 's3'.")
]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# -- inputs ----------------------------------------------------------------


class ListStudiesIn(_Model):
    pass


class ListSeriesIn(_Model):
    study_id: StudyId


class BuildModelIn(_Model):
    study_id: StudyId
    stack_id: StackId | None = Field(
        default=None, description="Leave out to use the stack chosen by the rules (recommended)."
    )
    task: Task | None = Field(
        default=None,
        description="Leave out to choose by the kind of scan. 'total' is for CT, 'total_mr' for MR.",
    )


class GetReportIn(_Model):
    report_id: ReportId
    structures: list[StructureId] | None = Field(
        default=None, max_length=200, description="Only these structures. Leave out for all."
    )
    page: int = Field(default=1, ge=1, le=1000, description="25 structures per page.")


class DescribeStructureIn(_Model):
    report_id: ReportId
    structure_id: StructureId
    language: Language
    audience: Audience


class RenderViewIn(_Model):
    report_id: ReportId
    view: View = Field(description="Where the camera stands, relative to the patient.")
    hide: list[StructureId] = Field(
        default_factory=list, max_length=200, description="Structures to leave out of the picture."
    )


class ExplainRequestIn(_Model):
    report_id: ReportId
    audience: Audience
    languages: list[Language] = Field(
        default=["en", "es"], min_length=1, max_length=2, description="Languages to write in."
    )


class ExplainSubmitIn(_Model):
    report_id: ReportId
    exchange_id: ExchangeId
    response: ExplainResponse = Field(description="Your texts, one entry per requested segment.")


# -- outputs ---------------------------------------------------------------


class StudyItem(_Model):
    study_id: str
    kind: Literal["synthetic", "public", "personal"]
    report_id: str | None = Field(default=None, description="The latest finished build, if any.")


class ListStudiesOut(_Model):
    studies: list[StudyItem]


class StackItem(_Model):
    stack_id: str
    role: Literal["primary", "fusion", "alternative", "rejected"]
    modality: Literal["CT", "MR", "other"]
    sequence: Literal["T1", "T2", "T2*", "PD", "STIR", "FLAIR", "DWI", "TOF"] | None = None
    n_slices: int
    orientation: Literal["axial", "coronal", "sagittal", "oblique"] | None = None
    shape: tuple[int, int, int] | None = None
    voxel_size_mm: tuple[float, float, float] | None = None
    slice_spacing_mm: float | None = None
    slice_thickness_mm: float | None = None
    best_tier: Tier | None = None
    reasons: list[Reason]


class ListSeriesOut(_Model):
    study_id: str
    chosen_stack_id: str | None = Field(
        description="The rules' choice. null: nothing can be built."
    )
    best_possible_tier: Tier | None
    reasons: list[Reason] = Field(description="Why this stack was chosen, or why none was.")
    stacks: list[StackItem]
    stacks_not_shown: int = 0


class BuildModelOut(_Model):
    status: Literal["complete", "stopped", "refused", "running"]
    report_id: str | None = Field(default=None, description="Set for 'complete' and 'stopped'.")
    has_3d_model: bool = False
    stack_id: str | None = None
    labels_from: Literal["segmentation_model", "supplied_label_map"] | None = None
    structures_by_state: dict[Literal["consistent", "check_with_care", "not_reliable"], int] = (
        Field(default_factory=dict)
    )
    reasons: list[Reason] = Field(
        default_factory=list, description="Why it was stopped or refused. Empty when complete."
    )


class GetReportOut(_Model):
    report_id: str
    page: int
    pages: int
    structures_in_report: int
    has_3d_model: bool
    facts: Facts = Field(description="The facts of this page. Counts cover the whole report.")
    quantity_texts: dict[str, dict[Language, str]] = Field(
        description="Quantity id to approved, rounded wording. State a number only in these words."
    )


class DescribeStructureOut(_Model):
    report_id: str
    structure_id: str
    language: Language
    audience: Audience
    text: str = Field(description="Checked text. Quote it unchanged.")
    not_assessed: str = Field(description="Show it with the text.")
    notice: str = Field(description="Show it with the text.")
    needs_human_approval: bool = Field(description="A person approves it before a patient sees it.")


class RenderViewOut(_Model):
    job_id: str
    image_id: str = Field(description="Names the picture for the person. You cannot open it.")
    status: Literal["job_written", "rendered", "render_failed"]
    view: View
    hidden: list[str]


class ExplainRequestOut(_Model):
    report_id: str
    exchange_id: str
    request_id: str = Field(description="Copy it into response.request_id.")
    instructions: str = Field(description="Rules for the text.")
    audience: Audience
    languages: list[Language]
    segments: list[SegmentSpec]
    placeholders: dict[str, dict[Language, str]]
    allowed_words: dict[Language, str] = Field(description="Separated by spaces.")


class ExplainSubmitOut(_Model):
    report_id: str
    exchange_id: str
    accepted: bool
    violations: list[Violation] = Field(
        description="Why the text was rejected, at most 40 entries."
    )
    violations_total: int
    text_in_use: Literal["yours", "templates"]
    needs_human_approval: bool = Field(description="A person approves it before it is shown.")


# -- the render job --------------------------------------------------------


class StillJob(_Model):
    """The job description of studio/templates/still.py, version 1."""

    template: Literal["still"] = "still"
    version: Literal[1] = 1
    model: str = Field(pattern=r"^/.+\.glb$")
    out_dir: str = Field(pattern=r"^/.+")
    views: list[View] = Field(min_length=1)
    width: int = Field(default=1600, ge=64, le=4096)
    height: int = Field(default=1600, ge=64, le=4096)
    samples: int = Field(default=64, ge=1, le=1024)
    hide: list[str] = Field(default_factory=list)


def json_schema(
    model: type[BaseModel], mode: Literal["validation", "serialization"]
) -> dict[str, Any]:
    """The model's JSON Schema without the generated titles, which only cost tokens."""

    def strip(node: Any) -> Any:
        if isinstance(node, dict):
            return {
                k: strip(v) for k, v in node.items() if not (k == "title" and isinstance(v, str))
            }
        return [strip(v) for v in node] if isinstance(node, list) else node

    return strip(model.model_json_schema(mode=mode))
