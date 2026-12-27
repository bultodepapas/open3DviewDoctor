"""Inputs and outputs of the tools. JSON Schemas are generated from these models.

The outputs are the whitelist: no field holds a path, a file name, a hash of an image, a date or
text from the study. An optional field without a value is left out of the answer, so an
agent never meets a bare null.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from trasluz.core.structures import Side
from trasluz.explain import ExplainResponse, Violation
from trasluz.explain.phrases import Audience, Language

from .wording import Checks, Coded, Text

#: The open tasks (trasluz.segment.totalseg.OPEN_TASKS; a test keeps the two equal).
Task = Literal["total", "total_mr"]
#: The views of studio/templates/still.py (a test keeps the two equal).
View = Literal["anterior", "posterior", "left", "right", "superior", "inferior"]
Preset = Literal["standard", "all"]
PRESETS: dict[Preset, tuple[View, ...]] = {
    "standard": ("anterior", "posterior", "left", "right"),
    "all": ("anterior", "posterior", "left", "right", "superior", "inferior"),
}
MAX_FOCUS = 24
Start = Literal["anterior", "posterior", "left", "right"]
#: Preset of a turntable to its number of frames. All run at the same speed.
TURNS = {"short": 24, "full": 72}
#: The regions of trasluz.skills (a test keeps the two equal).
Region = Literal[
    "chest", "abdomen_pelvis", "trunk", "head_neck", "brain", "spine", "limb", "upper_limb", "lower_limb"
]  # fmt: skip
#: The parts of trasluz.skills that have instructions of their own (a test keeps the two equal).
Part = Literal["brain", "head_neck", "chest", "abdomen_pelvis", "spine", "upper_limb", "lower_limb"]
Kind = Literal["synthetic", "public", "personal"]
Status = Literal["complete", "stopped", "refused", "running"]
#: How the latest run of a study stands, for a study that may have none.
Standing = Literal["complete", "stopped", "refused", "running", "failed", "never_run"]
PictureStatus = Literal["queued", "rendered", "render_failed"]
#: The template of studio/templates that makes the pictures.
Drawing = Literal["still", "context", "turntable", "look"]
#: The looks of design/tokens.json. Each is a preset of light and material; none moves a surface.
Look = Literal[
    "atlas", "crystal", "lantern", "through", "cutaway", "apart", "levels", "layers", "clay"
]  # fmt: skip
LookView = Literal[
    "anterior", "posterior", "left", "right", "superior", "inferior",
    "anterior_left", "anterior_right", "posterior_left", "posterior_right",
]  # fmt: skip
StudyId = Annotated[str, Field(pattern=r"^st_[0-9a-f]{16}$", description="From list_studies.")]
ReportId = Annotated[str, Field(pattern=r"^rp_[0-9a-f]{16}$", description="From build_model.")]
ExchangeId = Annotated[
    str, Field(pattern=r"^ex_[0-9a-f]{16}$", description="From explain_request.")
]
JobId = Annotated[str, Field(pattern=r"^jb_[0-9a-f]{16}$", description="From a render tool.")]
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
    include_measurements: bool = Field(
        default=False, description="true only when the person asked for sizes or volumes."
    )


class GetReportTextIn(_Model):
    report_id: ReportId
    language: Language
    audience: Audience


class DescribeStructureIn(_Model):
    report_id: ReportId
    structure_id: StructureId
    language: Language
    audience: Audience


Hide = Annotated[
    list[StructureId],
    Field(max_length=200, description="Structures to leave out of the pictures."),
]
Notice = Annotated[Language, Field(description="Of the notice drawn into the picture.")]


class RenderViewIn(_Model):
    report_id: ReportId
    preset: Preset | None = Field(
        default=None,
        description="'standard': front, back, left and right. 'all': also from above and below.",
    )
    views: list[View] | None = Field(
        default=None,
        min_length=1,
        max_length=6,
        description="Instead of preset: where the camera stands, relative to the patient.",
    )
    hide: Hide = Field(default_factory=list)

    @model_validator(mode="after")
    def _one_way_to_say_it(self) -> RenderViewIn:
        if (self.preset is None) == (self.views is None):
            raise ValueError("give either 'preset' or 'views'")
        return self


class RenderContextIn(_Model):
    report_id: ReportId
    views: list[View] = Field(
        min_length=1,
        max_length=6,
        description="Where the camera stands, relative to the patient. One picture each.",
    )
    focus: list[StructureId] = Field(
        min_length=1, max_length=MAX_FOCUS, description="The structures to draw solid."
    )
    hide: Hide = Field(default_factory=list)
    language: Notice = "en"

    @model_validator(mode="after")
    def _apart(self) -> RenderContextIn:
        if set(self.focus) & set(self.hide):
            raise ValueError("a structure cannot be both in 'focus' and in 'hide'")
        return self


class RenderLookIn(_Model):
    report_id: ReportId
    look: Look = Field(
        description="'atlas': solid, as in an anatomy book. 'crystal': glass bones, discs, canal "
        "and cord inside. 'lantern': the structures in 'focus' glow among the others. 'through': "
        "seen through, as light through glass. 'cutaway': cut open, with the study's own image on "
        "the cut. 'apart': lifted off each other. 'levels': coloured by region of the spine. "
        "'layers': side by side, each time with less in front. 'clay': shape alone."
    )
    views: list[LookView] = Field(
        default=["left"], min_length=1, max_length=6,
        description="Where the camera stands, relative to the patient. One picture each.",
    )  # fmt: skip
    focus: list[StructureId] = Field(
        default_factory=list, max_length=MAX_FOCUS,
        description="Only for 'lantern', and needed there: the structures that glow.",
    )  # fmt: skip
    close: list[StructureId] = Field(
        default_factory=list, max_length=MAX_FOCUS,
        description="Frame these structures. Empty: the whole model. Not for 'layers'.",
    )  # fmt: skip
    model: Literal["measured", "ai_version"] = Field(
        default="measured",
        description="'ai_version': the current version that an AI agent worked on. What is not "
        "measured in it carries its marks in the picture.",
    )
    spine_first: bool = Field(
        default=True,
        description="In an exam of the spine, what is not the spine is drawn faintly, or left out "
        "where parts are cut or lifted. No effect in other exams.",
    )
    hide: Hide = Field(default_factory=list)
    language: Notice = "en"

    @model_validator(mode="after")
    def _fits_the_look(self) -> RenderLookIn:
        if (self.look == "lantern") != bool(self.focus):
            raise ValueError("'focus' belongs to 'lantern', which needs it")
        if self.look == "layers" and self.close:
            raise ValueError("'layers' shows the whole model")
        if {*self.focus, *self.close} & set(self.hide):
            raise ValueError("a structure cannot be hidden and be in 'focus' or 'close'")
        return self


class RenderTurntableIn(_Model):
    report_id: ReportId
    start: Start = Field(default="anterior", description="Where the camera starts.")
    preset: Literal["short", "full"] = Field(
        default="short",
        description="'short': 24 frames. 'full': 72 frames, which turns more smoothly and takes "
        "longer to make. Every frame counts against the session's limit.",
    )
    hide: Hide = Field(default_factory=list)
    language: Notice = "en"


class RenderStatusIn(_Model):
    job_id: JobId


class ExplainRequestIn(_Model):
    report_id: ReportId
    audience: Audience
    languages: list[Language] = Field(
        default=["en", "es"], min_length=1, max_length=2, description="Languages to write in."
    )
    resend_rules: bool = Field(
        default=False, description="true if you no longer have the rules sent earlier."
    )


class ExplainSubmitIn(_Model):
    report_id: ReportId
    exchange_id: ExchangeId
    response: ExplainResponse = Field(description="Your texts, one entry per requested segment.")


class GetSkillsIn(_Model):
    study_id: StudyId | None = Field(
        default=None, description="Leave out to get only the core rules, which hold for all."
    )
    report_id: ReportId | None = Field(
        default=None, description="Of a build of this study: only then is the region known."
    )
    region: Region | None = Field(
        default=None,
        description="The part of the body a person named: 'my elbow' is upper_limb, 'my back' is "
        "spine. Never a guess of yours.",
    )
    part_seen: Part | None = Field(
        default=None,
        description="Only when 'identified' said part_unknown, the person did not name the part "
        "(then give 'region'), and a structure's name or a picture from a tool shows it. The "
        "number, direction and size of the slices do not. It chooses instructions and nothing "
        "else, counts only while no other source names a part, and is never told as a fact.",
    )
    audience: Audience | None = Field(default=None, description="Who reads the explanation.")
    studio: bool = Field(default=False, description="true when pictures or a video are wanted.")
    modelling: Literal["modeller", "auditor"] | None = Field(
        default=None,
        description="'modeller' to work on the shapes, 'auditor' to check another agent's version.",
    )
    resend: bool = Field(
        default=False, description="true if you no longer have the instructions sent earlier."
    )

    @model_validator(mode="after")
    def _about_a_study(self) -> GetSkillsIn:
        if self.study_id is None and (self.report_id or self.region or self.part_seen):
            raise ValueError("'report_id', 'region' and 'part_seen' need a 'study_id'")
        return self


# -- outputs ---------------------------------------------------------------


class Build(_Model):
    status: Standing
    status_text: Text
    report_id: str | None = Field(default=None, description="Absent when there is no report.")
    reasons: list[Coded] = Field(default_factory=list, description="Why it stopped or was refused.")


class StudyItem(_Model):
    study_id: str
    label: Text = Field(description="Use it to tell studies apart when you talk to a person.")
    kind: Kind
    kind_note: Text | None = Field(default=None, description="Say it when you explain this study.")
    latest: Build | None = Field(
        default=None,
        description="The latest run, or the status 'never_run'. Absent: you may not know.",
    )
    earlier: list[Build] = Field(
        default_factory=list, description="Up to 5 finished runs before it, newest first."
    )


class ListStudiesOut(_Model):
    studies: list[StudyItem]


class StackItem(_Model):
    stack_id: str
    role: Literal["primary", "fusion", "alternative", "rejected"]
    modality: Coded = Field(
        description="Kind of image: CT, MR, another DICOM code, or 'not_stated' for a file that "
        "does not say it."
    )
    sequence: Literal["T1", "T2", "T2*", "PD", "STIR", "FLAIR", "DWI", "TOF"] | None = None
    n_slices: int
    orientation: Literal["axial", "coronal", "sagittal", "oblique"] | None = None
    shape: tuple[int, int, int] | None = None
    voxel_size_mm: tuple[float, float, float] | None = Field(default=None, description="Rounded.")
    slice_spacing_mm: float | None = None
    slice_thickness_mm: float | None = None
    best_tier: Coded | None = None
    reasons: list[Coded]


class ListSeriesOut(_Model):
    study_id: str
    chosen_stack_id: str | None = Field(
        default=None, description="The rules' choice. Absent: nothing can be built."
    )
    best_possible_tier: Coded | None = None
    reasons: list[Coded] = Field(description="Why this stack was chosen, or why none was.")
    next_step: Text | None = Field(default=None, description="Set when nothing can be built.")
    stacks: list[StackItem]
    stacks_not_shown: int = 0


MustSay = Annotated[
    list[Coded],
    Field(
        default_factory=list,
        description="Say these in your next answer. Each is asked for once per run and session.",
    ),
]
Warnings = Annotated[
    list[Coded], Field(description="All that hold for this result, for when you need them again.")
]
ApprovedBy = Annotated[
    Coded | None, Field(default=None, description="Set when this call needed approval and got it.")
]


class BuildModelOut(_Model):
    status: Status
    status_text: Text
    note: Coded | None = Field(
        default=None, description="How this result came about, if not by a run of this call."
    )
    approved_by: ApprovedBy
    must_say: MustSay
    warnings: Warnings = Field(default_factory=list)
    reasons: list[Coded] = Field(default_factory=list, description="Why it stopped or was refused.")
    next_step: Text | None = Field(default=None, description="Who must do what now. Not you.")
    new_run_approval_id: str | None = Field(
        default=None, description="For the person, if they decide on a new run after the stop."
    )
    report_id: str | None = Field(default=None, description="Set for 'complete' and 'stopped'.")
    earlier_report_id: str | None = Field(
        default=None, description="The latest report before this run. It still exists."
    )
    has_3d_model: bool = False
    stack_id: str | None = None
    labels_from: Coded | None = None
    counts: list[Coded] = Field(default_factory=list, description="Structures by state, in words.")
    kind_note: Text | None = None


class StructureItem(_Model):
    id: str
    name: Text = Field(description="Holds the side, if there is one.")
    clinical_name: str
    key: str | None = Field(default=None, description="The project's key, as skills use it.")
    side: Side | None = Field(default=None, description="Absent: the structure has no side.")
    partial: bool | None = Field(
        default=None,
        description="true: it reaches the end of the images and goes on beyond them. Absent: not "
        "known.",
    )
    tier: Coded
    state: Coded
    reasons: list[Coded] = Field(default_factory=list, description="Report them with the state.")
    checks: Checks = Field(description="Checks of this structure alone.")
    rank_by_model_volume: int | None = Field(
        default=None, description="1 has the most voxels in this model. See 'ranking_note'."
    )


class Measurement(_Model):
    id: str
    structure_id: str | None = None
    text: Text


class GetReportOut(_Model):
    report_id: str
    page: int
    pages: int
    structures_in_report: int
    has_3d_model: bool
    kind_note: Text | None = None
    must_say: MustSay
    warnings: Warnings
    limits: list[Coded] = Field(description="Limits that hold for every model.")
    modality: Coded
    best_possible_tier: Coded
    outlines_reviewed: Coded = Field(description="Whether a person reviewed the outlines.")
    counts: list[Coded] = Field(description="Structures in the whole report, in words.")
    checks_note: Text = Field(description="How study_checks and a structure's checks relate.")
    study_checks: Checks = Field(description="Checks of the scan as a whole.")
    structures: list[StructureItem]
    largest_by_model_volume: str | None = Field(
        default=None, description="Structure id. Absent on a tie or without a confirmed scale."
    )
    ranking_note: Text | None = Field(default=None, description="Say it when you use a rank.")
    measurements: list[Measurement] | None = Field(
        default=None, description="Only on request. State a number only in these words."
    )
    not_assessed: list[Coded]
    notice: Text


class Approval(_Model):
    """Whether a person must approve a text, and what the agent does until then."""

    state: Literal["not_needed", "waiting", "approved"]
    approval_id: str | None = None
    what_to_do: Text = Field(description="May be said to the person as it is.")


class Shared(_Model):
    """What belongs with every text of one report. Once per result."""

    not_assessed: str
    notice: str
    kind_note: str | None = None
    draft_note: str | None = Field(
        default=None, description="Set while the fixed wording awaits its clinical review."
    )
    ai_label: str | None = Field(default=None, description="Set when a model wrote the text.")


class StructureText(_Model):
    structure_id: str
    text: str


class ReportText(_Model):
    """The explanation of one report for one audience in one language, ready to quote."""

    audience: Audience
    language: Language
    source: Literal["templates", "model"] = Field(
        description="'model': written in explain_submit. 'templates': the fixed wording."
    )
    approval: Approval
    summary: str
    limits: str
    structures: list[StructureText]
    shared: Shared


class GetReportTextOut(_Model):
    report_id: str
    text: ReportText = Field(description="Quote it unchanged.")
    must_say: MustSay
    warnings: Warnings


class DescribeStructureOut(_Model):
    report_id: str
    structure_id: str
    language: Language
    audience: Audience
    source: Literal["templates", "model"]
    approval: Approval
    must_say: MustSay
    warnings: Warnings
    text: str = Field(description="Checked text. Quote it unchanged.")
    shared: Shared = Field(description="Show it with the text, once per conversation turn.")


class NamedStructure(_Model):
    """A structure that a picture leaves out or draws without its marks."""

    id: str
    name: Text | None = None
    state: Coded | None = None
    reasons: list[Coded] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _from_an_id(cls, value: Any) -> Any:
        # Orders written before the names were added hold the id alone.
        return {"id": value} if isinstance(value, str) else value


class Picture(_Model):
    image_id: str = Field(description="Names the picture for the person. You cannot open it.")
    view: LookView | None = Field(default=None, description="Absent for a video.")
    view_text: Text | None = Field(default=None, description="The name of the view.")
    camera: Text = Field(description="Where the camera stands, with what is not confirmed.")


class RenderOut(_Model):
    job_id: str
    status: PictureStatus
    status_text: Text
    reason: Coded | None = Field(default=None, description="Set when the status is render_failed.")
    approved_by: ApprovedBy
    must_say: MustSay
    warnings: Warnings
    drawing: Drawing
    look: Look | None = Field(default=None, description="Set for a picture of render_look.")
    drawing_text: Text | None = Field(default=None, description="Say it with the pictures.")
    pictures: list[Picture]
    focus: list[str] | None = Field(default=None, description="Ids of the structures drawn solid.")
    hidden: list[NamedStructure] = Field(description="The structures left out.")
    marks_not_drawn: list[NamedStructure] | None = Field(
        default=None,
        description="The structures drawn without a mark for their state or for the edge of the "
        "scan. Say their state and reasons.",
    )
    kind_note: Text | None = None


class RenderStatusOut(RenderOut):
    structures_shown: list[str] | None = Field(
        default=None, description="Ids, as the renderer recorded them."
    )
    geometry: Coded | None = Field(
        default=None, description="Set when the renderer recorded that the geometry is unchanged."
    )
    renderer_version: str | None = None


class Rules(_Model):
    instructions: str | None = Field(default=None, description="Rules for the texts.")
    allowed_words: dict[Language, str] = Field(description="Separated by spaces.")


class Segment(_Model):
    section: str
    structure_id: str | None = None
    required: list[str]
    optional: list[str] | None = None
    verbatim: Literal[True] | None = Field(
        default=None, description="The text is the required placeholder alone."
    )
    max_chars: int


class ExplainRequestOut(_Model):
    report_id: str
    approved_by: ApprovedBy
    exchange_id: str
    request_id: str = Field(description="Copy it into response.request_id.")
    rules_id: str = Field(description="Names the rules that hold for this request.")
    rules: Rules | None = Field(
        default=None,
        description="Sent once per session. Absent: the rules with this rules_id still hold.",
    )
    audience: Audience
    languages: list[Language]
    segments: list[Segment]
    placeholders: dict[str, dict[Language, str]] = Field(description="What each one turns into.")


class TextInUse(_Model):
    audience: Audience
    language: Language
    source: Literal["templates", "model"]


class ExplainSubmitOut(_Model):
    report_id: str
    exchange_id: str
    accepted: bool = Field(description="Whether your text passed the checker.")
    violations: list[Violation] = Field(
        description="Why the text was rejected, at most 40 entries."
    )
    violations_total: int
    texts: list[ReportText] = Field(
        description="One per language, filled in: yours if accepted, otherwise the templates."
    )
    texts_in_use: list[TextInUse] = Field(
        description="What get_report_text returns now, for every audience and language."
    )


class SkillText(_Model):
    name: str
    instructions: str


class Identified(_Model):
    """What the study is, as far as rules can tell. It chooses the instructions."""

    kinds: list[Literal["CT", "MR", "xray", "other", "unclear"]] = Field(
        description="The kinds of image in the study. 'unclear': a file that does not say whether "
        "it is CT or MR, or a CT or MR that cannot be used; list_series gives the reason. Empty: "
        "nothing that can be used."
    )
    parts: dict[Part, Literal["labelled_structures", "scanner_code", "person", "agent"]] = Field(
        description="Each part of the body the images show, and what says so. "
        "'labelled_structures' is the strongest and exists only after a build."
    )
    part_unknown: bool = Field(
        description="true: no source names a part. If the person named it, call again with "
        "'region'. For a CT or MR without a model go on: the build names it. identify-study says "
        "the rest."
    )
    layers: dict[str, list[str]] = Field(
        description="The skills that apply, by layer: always, kind, part, kind_and_part, reader, "
        "work, work_and_part. Where two disagree, the later one holds, under the core rules."
    )


class GetSkillsOut(_Model):
    identified: Identified | None = Field(default=None, description="Absent without a study_id.")
    skills: list[SkillText] = Field(description="Those this session was not given yet.")
    already_sent: list[str] = Field(
        default_factory=list, description="These apply too. You have them; follow them."
    )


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


class _StudioJob(_Model):
    """What the version 2 templates have in common. studio/validate_job.py checks the values."""

    version: Literal[2] = 2
    model: str
    model_sha256: str
    labels: str | None = None
    out_dir: str
    width: int = 1200
    height: int = 1200
    samples: int = 64
    hide: list[str] = Field(default_factory=list)
    language: Language = "en"


class ContextJob(_StudioJob):
    """The job description of studio/templates/context.py, version 2."""

    template: Literal["context"] = "context"
    views: list[View]
    focus: list[str]


class TurntableJob(_StudioJob):
    """The job description of studio/templates/turntable.py, version 2."""

    template: Literal["turntable"] = "turntable"
    start: Start
    frames: int
    fps: int = 12


class LookJob(_StudioJob):
    """The job description of studio/templates/look.py, version 2."""

    template: Literal["look"] = "look"
    look: Look
    views: list[LookView]
    focus: list[str] = Field(default_factory=list)
    close: list[str] = Field(default_factory=list, description="Framed on these, not on the whole.")
    around: list[str] = Field(default_factory=list, description="Drawn faintly: not the subject.")
    image: str | None = None
    more: str | None = Field(default=None, description="The file of tier D of an AI version.")
    more_sha256: str | None = None


class CompareJob(_StudioJob):
    """The job description of studio/templates/compare.py, version 2. ``run`` and
    ``agent_version`` are the numbers in the titles."""

    template: Literal["compare"] = "compare"
    width: int = 1800
    height: int = 1100
    samples: int = 32
    views: list[LookView]
    more: str | None = None
    more_sha256: str | None = None
    run: int | None = None
    agent_version: int | None = None
    other_model: str
    other_model_sha256: str
    other_labels: str | None = None
    other_more: str | None = None
    other_more_sha256: str | None = None
    other_run: int | None = None
    other_agent_version: int | None = None
    close: list[str] = Field(default_factory=list, description="Framed on these, not on the whole.")
    titled: Literal["by_run", "before_and_now"] = "by_run"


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
