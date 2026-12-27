"""Eyes for the two agents: a ready picture of a modelled part beside the images, and its numbers.

What leaves is decided here. A picture that holds pixels of the study goes to the agent's provider
only for a public or synthetic study, or for a personal one whose entry says that a person agreed to
exactly that (``StudyEntry.pictures_to_provider``). Otherwise the same contours are drawn on black.
An agent that cannot see, or that has used up its pictures, gets the numbers alone. The numbers
are measured by scripts, so nothing is lost but the look.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from trasluz.modeler import phrases
from trasluz.modeler.eyes import MAX_PARTS, MAX_SLICES, Eyes, Given, NotShown
from trasluz.modeler.records import MAIN, CandidateManifest, read_mesh
from trasluz.modeler.workspace import Modelling
from trasluz.simulate.study import Series

from .context import Context
from .errors import ToolError
from .modelling import SUBMITTED, PartName, WorkspaceId, _id, _not_the_modeller, _open
from .schemas import StructureId
from .wording import Coded

#: Rows of numbers in one answer: every slice of a montage counts for every structure.
MAX_ROWS = 48


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LookIn(_Model):
    workspace_id: WorkspaceId
    structure_ids: list[StructureId] = Field(min_length=1, max_length=MAX_PARTS)
    what: Literal["slice", "montage", "simulated", "surface", "shadow"] = Field(
        description="'slice': the contours on one original slice. 'montage': one or more "
        "structures on several slices. 'simulated': that slice, and beside it the slice that the "
        "model alone would give. 'surface': one structure from a side, before and now. 'shadow': "
        "the outlines of the model as an X-ray would throw them."
    )
    part: PartName = Field(default=MAIN, description="For an added part: with its one structure.")
    series: str | None = Field(
        default=None, pattern=r"^v[1-9][0-9]?$",
        description="From 'series' of an earlier answer. Absent: the one the model was built from.",
    )  # fmt: skip
    slices: list[Annotated[int, Field(ge=1, le=5000)]] = Field(
        default_factory=list, max_length=MAX_SLICES,
        description="Numbers of slices, from 1, such as worst_slice. Empty: chosen for you.",
    )  # fmt: skip
    side: Literal["front", "back", "left_side", "right_side", "head", "foot"] = Field(
        default="front", description="For 'surface'. A 'shadow' takes 'front' or 'right_side'."
    )
    show_support: bool = Field(
        default=False,
        description="For 'surface': pale where a slice shows the surface, blue between slices, "
        "orange where no slice supports it.",
    )


class SeriesSaid(_Model):
    id: str
    direction: Literal["sagittal", "coronal", "axial"]
    slices: int
    built_from: bool = Field(description="The model was built from this one.")


class LookRow(_Model):
    """One structure on one slice, or on one shadow. Lengths are in millimetres. They compare a
    drawing with a picture and are no measurement of the body."""

    structure_id: str
    slice: int | None = None
    outline_mean_mm: float | None = Field(
        default=None, description="Mean distance to the outline that was found on this slice."
    )
    outline_p95_mm: float | None = Field(default=None, description="95 % of it stays within this.")
    outline_overlap_pct: float | None = Field(default=None, description="100: the same pixels.")
    edge_mean_mm: float | None = Field(
        default=None, description="Mean distance to the nearest clear edge of the image."
    )
    edge_mean_by_chance_mm: float | None = Field(
        default=None,
        description="The same for a contour that was moved aside. An 'edge_mean_mm' that is not "
        "clearly smaller says nothing.",
    )
    edge_found_pct: float | None = Field(
        default=None, description="Share of the contour with a clear edge near it."
    )
    shifted_mm: float | None = Field(
        default=None,
        description="Another series only: how far the whole contour lies aside. The person may "
        "have moved between the two.",
    )
    outline_mean_mm_before: float | None = None
    outline_p95_mm_before: float | None = None
    outline_overlap_pct_before: float | None = None
    edge_mean_mm_before: float | None = Field(
        default=None, description="'_before': the same number of the measured surface."
    )
    points_seen_pct: float | None = Field(default=None, description="Points that a slice shows.")
    points_between_pct: float | None = Field(
        default=None, description="Points between two slices that neither speaks against."
    )
    points_inferred_pct: float | None = Field(
        default=None, description="Points that no slice supports."
    )


class LookOut(_Model):
    picture: Coded = Field(description="Whether a picture came with this answer, and of what kind.")
    drawn: dict[str, Any] = Field(description="What the picture shows, in numbers and ids.")
    rows: list[LookRow] = Field(default_factory=list)
    rows_left_out: int = 0
    series: list[SeriesSaid] = Field(description="All series that can be looked at.")
    note: Coded


def _coded(code: str) -> Coded:
    return Coded(code=code, text=phrases.say("look", code))


def scan_allowed(ctx: Context, m: Modelling) -> bool:
    """Whether pixels of this study's images may go to whoever runs the agent."""
    record = ctx.workspace.run(m.run.path.parent.name)
    if record is None:
        return False
    entry = ctx.workspace.study(record.study)
    return entry.data_class in ctx.policy.picture_classes or entry.pictures_to_provider


def _said(s: Series) -> SeriesSaid:
    return SeriesSaid(id=s.id, direction=s.direction, slices=s.count, built_from=s.source)  # type: ignore[arg-type]


def _look(ctx: Context, m: Modelling, args: LookIn, given: Given) -> LookOut:
    eyes, session = Eyes(m.run), ctx.session
    sees = session.sees_pictures and session.spent("pictures") < ctx.policy.max_pictures
    scan = scan_allowed(ctx, m)
    code = "with_scan" if scan else "without_scan"
    if not session.sees_pictures:
        code = "cannot_see"
    elif not sees:
        code = "no_more_pictures"
    number = args.slices[0] if args.slices else None
    try:
        if args.what in ("slice", "simulated"):
            if len(args.slices) > 1:
                raise NotShown("one_slice")
            made = eyes.slice(
                given, series=args.series, number=number, scan=scan,
                simulated=args.what == "simulated",
            )  # fmt: skip
        elif args.what == "montage":
            made = eyes.montage(given, series=args.series, slices=args.slices, scan=scan)
        elif args.what == "surface":
            made = eyes.surface(given, side=args.side, classes=args.show_support)
        else:
            if args.side not in ("front", "right_side"):
                raise NotShown("shadow_side")
            made = eyes.shadow(given, side=args.side, scan=scan)
    except NotShown as error:
        raise ToolError("no_look", reason=_coded(error.code).model_dump()) from None
    picture, rows = made
    if picture.holds_scan and not scan:  # must not happen; the templates were told so
        raise ToolError("result_blocked")
    if sees and session.spend("pictures", ctx.policy.max_pictures):
        session.pictures.append(picture.png())
        if not picture.holds_scan and scan:
            code = "drawing_only"
    known = LookRow.model_fields
    said = [LookRow(structure_id=r["id"], **{k: v for k, v in r.items() if k in known}) for r in rows]
    # The furthest from what the slices show first, so that a cut list loses the least.
    said.sort(key=lambda r: -(r.outline_mean_mm if r.outline_mean_mm is not None else r.edge_mean_mm or 0))
    return LookOut(
        picture=_coded(code),
        drawn={k: v for k, v in picture.facts.items() if v is not None},
        rows=said[:MAX_ROWS],
        rows_left_out=max(len(said) - MAX_ROWS, 0),
        series=[_said(s) for s in eyes.series],
        note=_coded("what_it_is"),
    )


def model_look(ctx: Context, args: LookIn) -> LookOut:
    """The parts of the workspace as they are now."""
    with _open(ctx, args.workspace_id) as m:
        given: Given = {}
        for i in args.structure_ids:
            key = m.key(i)
            kept = m.state.parts.get(i, {}).get(args.part)
            if kept is None and args.part != MAIN:
                raise ToolError("no_look", reason=_coded("no_such_part").model_dump())
            mesh = read_mesh(m.folder / kept.file, kept.sha256) if kept else m.run.measured(key)
            given[i] = (mesh, key, kept.role if kept else "surface")
        return _look(ctx, m, args, given)


def audit_look(ctx: Context, args: LookIn) -> LookOut:
    """The parts of the version that was handed in, for the second agent."""
    with _open(ctx, args.workspace_id) as m:
        _not_the_modeller(ctx, m)
        if not m.state.submissions:
            raise ToolError("nothing_submitted")
        folder = m.folder / SUBMITTED
        parts = {(_id(m, p.key), p.part): p for p in CandidateManifest.load(folder).parts}
        given: Given = {}
        for i in args.structure_ids:
            p = parts.get((i, args.part))
            if p is None:
                raise ToolError("unknown_part", parts=[f"{i} {args.part}"])
            given[i] = (read_mesh(folder / p.file, p.sha256), p.key, p.role)
        return _look(ctx, m, args, given)


def specs(spec: Any, available: Callable[[], bool]) -> tuple[Any, ...]:
    shared = (
        " 'rows' holds the numbers behind the picture, the largest departure first. They come from "
        "scripts: where your eyes and the numbers disagree, the numbers count. A picture shows a "
        "place to work on. It is no reason to say anything about the person."
    )
    return (
        spec(
            name="model_look", handler=model_look, input=LookIn, output=LookOut,
            description="Look at parts of your workspace beside the images: contours on original "
            "slices, also of a series that the model was not built from, the slice that the model "
            "alone would give, the surface before and now, or the shadow it would throw." + shared,
            available=available, read_only=True,
        ),
        spec(
            name="audit_look", handler=audit_look, input=LookIn, output=LookOut,
            description="For the second agent: look at parts of the version that was handed in, "
            "with the workspace_id from audit_get, beside the images and the measured surface."
            + shared,
            available=available, read_only=True,
        ),
    )  # fmt: skip


__all__ = ["audit_look", "model_look", "scan_allowed", "specs"]
