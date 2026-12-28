"""Eyes for the two agents: a ready picture of a modelled part beside the images, and its numbers.

What leaves is decided here. A picture that holds pixels of the study goes to the agent's provider
only for a public or synthetic study, or for a personal one whose entry says that a person agreed to
exactly that (``StudyEntry.pictures_to_provider``). Otherwise the same contours are drawn on black.
An agent that cannot see, or that has used up its pictures, gets the numbers alone. The numbers
are measured by scripts, so nothing is lost but the look.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from trasluz.mesh import TriangleMesh
from trasluz.modeler import phrases
from trasluz.modeler.eyes import MAX_PARTS, MAX_SLICES, Eyes, Given, NotShown
from trasluz.modeler.places import worst_place
from trasluz.modeler.records import MAIN, CandidateManifest, PartVerdict, read_mesh
from trasluz.modeler.workspace import Modelling
from trasluz.simulate.looks import SIDES
from trasluz.simulate.picture import write
from trasluz.simulate.study import Series

from . import portrait
from .context import Context
from .errors import ToolError
from .modelling import (
    SUBMITTED,
    SUBMITTED_BEFORE,
    PartName,
    WorkspaceId,
    _as_verdict,
    _id,
    _not_the_modeller,
    _open,
)
from .schemas import StructureId
from .wording import Coded

#: Rows of numbers in one answer: every slice of a montage counts for every structure.
MAX_ROWS = 48


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LookIn(_Model):
    workspace_id: WorkspaceId
    structure_ids: list[StructureId] = Field(
        default_factory=list, max_length=MAX_PARTS,
        description="May be empty for 'changed' (all that changed) and for the looks in 3D but "
        "'lantern' (the whole model).",
    )  # fmt: skip
    what: Literal[
        "worst", "changed", "slice", "montage", "simulated", "surface", "shadow",
        "atlas", "lantern", "crystal", "clay", "apart", "cutaway",
    ] = Field(
        description="'worst': one part at the place where the check that refuses it, or is closest "
        "to its limit, found the most: the contours on the slice through it, and the surface around "
        "it, with the place ringed. 'changed': the version before and the one now from the same place, "
        "and the one now coloured by how far it moved. 'slice': the contours on one original slice. 'montage': one or more "
        "structures on several slices. 'simulated': that slice, and beside it the slice that the "
        "model alone would give. 'surface': one structure from a side, before and now. 'shadow': "
        "the outlines of the model as an X-ray would throw them. The others draw the whole model "
        "in 3D as it would be handed in now, with the marks of what is not measured, and have no "
        "'rows': 'atlas': natural colours, for the whole. 'lantern': your structures glow in place. 'crystal': glass bones, with discs, "
        "canal and cord inside. 'clay': shape alone. 'apart': lifted off each other. 'cutaway': "
        "cut open, with the original image on the cut; only where that image may be sent. They "
        "take a minute or more."
    )  # fmt: skip
    part: PartName = Field(default=MAIN, description="For an added part: with its one structure.")
    version: Literal["now", "not_kept", "handed_in"] | None = Field(
        default=None,
        description="'not_kept': the last result of this part that did not stay, such as a refused "
        "one; not in 3D but for 'worst'. 'handed_in': as last handed in. Absent: 'not_kept' for "
        "'worst' if there is one, otherwise 'now'. The second agent always sees what was handed in.",
    )
    check: str | None = Field(
        default=None, pattern=r"^[a-z0-9_]{3,40}$",
        description="For 'worst': another check, by its name in 'readings'.",
    )  # fmt: skip
    series: str | None = Field(
        default=None, pattern=r"^v[1-9][0-9]?$",
        description="From 'series' of an earlier answer. Absent: the one the model was built from.",
    )  # fmt: skip
    slices: list[Annotated[int, Field(ge=1, le=5000)]] = Field(
        default_factory=list, max_length=MAX_SLICES,
        description="Numbers of slices, from 1, such as worst_slice. Empty: chosen for you.",
    )  # fmt: skip
    side: Literal[
        "front", "back", "left_side", "right_side", "head", "foot",
        "front_left", "front_right", "back_left", "back_right",
    ] = Field(
        default="front",
        description="For 'surface' and the looks in 3D. A 'shadow' takes 'front' or 'right_side'. "
        "The slanting ones, such as 'back_left', are for the looks in 3D.",
    )  # fmt: skip
    close: bool = Field(
        default=True,
        description="For the looks in 3D: framed on your structures. false: the whole model.",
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
    pictures_left: int | None = Field(
        default=None, description="Of this session. Absent: no pictures can be passed on here."
    )
    picture_budget: int | None = Field(
        default=None, description="All pictures of this session. Said with the first."
    )


def _coded(code: str) -> Coded:
    return Coded(code=code, text=phrases.say("look", code))


def scan_allowed(ctx: Context, m: Modelling) -> bool:
    """Whether pixels of this study's images may go to whoever runs the agent."""
    record = ctx.workspace.run(m.run.path.parent.name)
    if record is None:
        return False
    entry = ctx.workspace.study(record.study)
    return entry.data_class in ctx.policy.picture_classes or entry.pictures_to_provider


def _budget(ctx: Context) -> dict[str, int]:
    """After a picture was taken: what is left of them, and with the first how many there were."""
    if not ctx.session.sees_pictures:
        return {}
    all_, spent = ctx.policy.max_pictures, ctx.session.spent("pictures")
    return {"pictures_left": max(all_ - spent, 0)} | ({"picture_budget": all_} if spent <= 1 else {})


def _said(s: Series) -> SeriesSaid:
    return SeriesSaid(id=s.id, direction=s.direction, slices=s.count, built_from=s.source)  # type: ignore[arg-type]


def _refused(code: str) -> ToolError:
    return ToolError("no_look", reason=_coded(code).model_dump())


def _must_see(ctx: Context) -> None:
    """A look in 3D has no numbers, so without a picture there is nothing."""
    if not ctx.session.sees_pictures:
        raise _refused("picture_only")
    if ctx.session.spent("pictures") >= ctx.policy.max_pictures:
        raise _refused("picture_budget")


def _shown(ctx: Context, made: portrait.Portrait, note: str, scan: bool = False) -> LookOut:
    ctx.session.spend("pictures", ctx.policy.max_pictures)
    ctx.session.pictures.append(made.png)
    return LookOut(
        picture=_coded("with_scan" if scan else "drawing_only"),
        drawn={k: v for k, v in made.facts.items() if v is not None},
        series=[], note=_coded(note), **_budget(ctx),
    )  # fmt: skip


def _changed(ctx: Context, m: Modelling, args: LookIn, before: Path | None, now: Path) -> LookOut:
    """Two versions side by side. Without an earlier one: the measured model and this one."""
    _must_see(ctx)
    found = portrait.changed_parts(before, now)
    wanted = {m.key(i) for i in args.structure_ids}
    said = {f"{_id(m, k)} {part}": how for (k, part), how in found.items() if not wanted or k in wanted}
    if not said:
        raise _refused("nothing_changed")
    keys = list(dict.fromkeys(k for k, _ in found if not wanted or k in wanted))
    try:
        made = portrait.side_by_side(m, before, now, keys if args.close else [], side=args.side)
    except NotShown as error:
        raise _refused(error.code) from None
    made.facts["changed"] = said
    made.facts["compared_with"] = "the measured model" if before is None else "the version before"
    return _shown(ctx, made, "what_a_change_is")


def _portrait(ctx: Context, m: Modelling, args: LookIn, given: Given, candidate: Path) -> LookOut:
    """A look of the whole model in 3D."""
    image = None
    _must_see(ctx)
    if not given and args.what == "lantern":
        raise _refused("name_a_structure")
    if args.what == "cutaway":
        if not scan_allowed(ctx, m):
            raise _refused("cut_needs_scan")
        if args.side in ("head", "foot"):
            raise _refused("cut_side")
        image = next((s.volume_path for s in Eyes(m.run).series if s.source), None)
        if image is None:
            raise _refused("no_images")
    wanted = {i: (key, args.part) for i, (_, key, _) in given.items()}
    try:
        made = portrait.portrait(
            m, candidate, wanted, look=args.what, side=args.side, close=args.close and bool(given),
            image=image,
        )
    except NotShown as error:
        raise _refused(error.code) from None
    return _shown(ctx, made, "what_a_portrait_is", scan=image is not None)


Judged = Callable[[], PartVerdict]


def _look(
    ctx: Context, m: Modelling, args: LookIn, given: Given, parents: dict[str, TriangleMesh],
    judged: Judged, refused: bool = False,
) -> LookOut:  # fmt: skip
    """A look beside the images. ``judged``: what the checks said about the one part of 'worst'."""
    if args.side not in SIDES:
        raise _refused("slanting_side")
    if not given:
        raise _refused("name_a_structure")
    eyes, session = Eyes(m.run, parents), ctx.session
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
        elif args.what == "worst":
            if len(given) != 1:
                raise NotShown("one_structure")
            ((mesh, _, role),) = given.values()
            place = worst_place(m.run, role, mesh, judged(), args.check)
            if place is None:
                raise NotShown("no_such_check" if args.check else "no_place")
            made = eyes.spot(given, place, scan=scan, refused=refused)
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
    if refused:
        picture.facts["accepted"] = False
        if args.what != "worst":  # which says it itself
            write(picture.rgb, "not accepted", (20, 5), size=13)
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
        **_budget(ctx),
    )


def _measured(m: Modelling, key: str) -> PartVerdict:
    """The pipeline's own surface, for which no limit counts: it is where all of them start."""
    return PartVerdict(key=key, part=MAIN, role="surface", decision="measured", numbers=m.run.numbers(key))


def model_look(ctx: Context, args: LookIn) -> LookOut:
    """The parts of the workspace: as they are now, as they were tried, or as they were handed in."""
    with _open(ctx, args.workspace_id) as m:
        if args.version == "handed_in":
            return _handed_in(ctx, m, args)
        if args.what == "changed":
            last = m.folder / SUBMITTED if m.state.submissions else None
            return _changed(ctx, m, args, last, m.candidate(portrait.CANDIDATE))
        given: Given = {}
        parents, verdicts, tried = {}, {}, False
        for i in args.structure_ids:
            key = m.key(i)
            kept = m.state.parts.get(i, {}).get(args.part)
            last = None
            if args.version == "not_kept" or (args.version is None and args.what == "worst"):
                last = m.not_kept(i, args.part)
            if last is not None:
                tried, (mesh, role, verdicts[i]) = True, last
            elif args.version == "not_kept":
                raise _refused("nothing_refused")
            elif kept is None and args.part != MAIN:
                raise _refused("no_such_part")
            else:
                mesh = read_mesh(m.folder / kept.file, kept.sha256) if kept else m.run.measured(key)
                role = kept.role if kept else "surface"
                verdicts[i] = kept.verdict if kept else _measured(m, key)
            given[i] = (mesh, key, role)
            if args.part != MAIN:
                own = m.state.parts.get(i, {}).get(MAIN)
                parents[i] = read_mesh(m.folder / own.file, own.sha256) if own else m.run.measured(key)
        if args.what in portrait.LOOKS:
            if tried:
                raise _refused("not_kept_not_in_3d")
            return _portrait(ctx, m, args, given, m.candidate(portrait.CANDIDATE))
        return _look(ctx, m, args, given, parents, lambda: verdicts[args.structure_ids[0]], tried)


def _handed_in(ctx: Context, m: Modelling, args: LookIn) -> LookOut:
    """The parts of the version that was handed in, whoever looks."""
    if not m.state.submissions:
        raise ToolError("nothing_submitted")
    folder, before = m.folder / SUBMITTED, m.folder / SUBMITTED_BEFORE
    if args.what == "changed":
        return _changed(ctx, m, args, before if before.is_dir() else None, folder)
    parts = {(_id(m, p.key), p.part): p for p in CandidateManifest.load(folder).parts}
    given: Given = {}
    parents = {}
    for i in args.structure_ids:
        p = parts.get((i, args.part))
        if p is None:
            raise ToolError("unknown_part", parts=[f"{i} {args.part}"])
        given[i] = (read_mesh(folder / p.file, p.sha256), p.key, p.role)
        if args.part != MAIN:
            own = parts.get((i, MAIN))
            parents[i] = read_mesh(folder / own.file, own.sha256) if own else m.run.measured(p.key)
    if args.what in portrait.LOOKS:
        return _portrait(ctx, m, args, given, folder)

    def judged() -> PartVerdict:
        _, record = portrait.compose(m, folder)  # judged again from the files, and kept for the next look
        ((_, key, _),) = given.values()
        structure = next(x for x in record.structures if x.key == key)
        return _as_verdict(key, next(p for p in structure.parts if p.part == args.part))

    return _look(ctx, m, args, given, parents, judged)


def audit_look(ctx: Context, args: LookIn) -> LookOut:
    """The parts of the version that was handed in, for the second agent."""
    with _open(ctx, args.workspace_id) as m:
        _not_the_modeller(ctx, m)
        return _handed_in(ctx, m, args)


def specs(spec: Any, available: Callable[[], bool]) -> tuple[Any, ...]:
    shared = (
        " 'rows' holds the numbers behind the picture, the largest departure first. They come from "
        "scripts: where your eyes and the numbers disagree, the numbers count. A picture shows a "
        "place to work on. It is no reason to say anything about the person."
    )
    return (
        spec(
            name="model_look", handler=model_look, input=LookIn, output=LookOut,
            description="Look at parts of your workspace beside the images: the place where a check "
            "fails, contours on original "
            "slices, also of a series that the model was not built from, the slice that the model "
            "alone would give, the surface before and now, the shadow it would throw, or the whole "
            "model in 3D." + shared,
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
