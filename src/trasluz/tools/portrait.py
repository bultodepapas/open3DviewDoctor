"""One of the studio's looks of a model that an agent is working on.

The picture is made as the application's pictures are: a reviewed template, a checked job, Blender as
a separate program. Nothing of it runs in the sandbox of the agent's scripts, and the agent chooses
from enumerations alone. The model is put together by ``trasluz.modeler.merge``, the same way as the
version that a person would get, so a part that is modelled, inferred or an illustration is judged
by the scripts first and carries its mark in the picture.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from trasluz.core.hashing import sha256_file
from trasluz.core.run_folder import not_the_spine
from trasluz.modeler import rules
from trasluz.modeler.eyes import NotShown
from trasluz.modeler.merge import AgentModel, merge
from trasluz.modeler.records import MAIN, CandidateManifest
from trasluz.modeler.workspace import Modelling

from . import schemas as s
from . import studio_run
from .pictures import (
    RENDER_RECORD,
    JobRefused,
    _with_parts,
    accept,
    model_files,
    studio_present,
)

LOOKS = ("atlas", "lantern", "crystal", "clay", "apart", "cutaway")
#: The side as the other looks of an agent name it, and as the studio does.
VIEWS: dict[str, s.LookView] = {
    "front": "anterior", "back": "posterior", "left_side": "left", "right_side": "right",
    "head": "superior", "foot": "inferior", "front_left": "anterior_left",
    "front_right": "anterior_right", "back_left": "posterior_left", "back_right": "posterior_right",
}  # fmt: skip
FOLDER, CANDIDATE = "portrait", "portrait-parts"
FOLDER_BEFORE = "portrait-before"
_MADE_FROM = "made-from.txt"
#: An agent waits for the answer. Most of this is the queue for the graphics card.
TIMEOUT_S = 600
_SIZE_PX, _SAMPLES = 1000, 16
#: Names that a job may be framed on: the studio's own limit.
MAX_CLOSE = 24
#: Three models in a row.
_ROW_PX = (1500, 920)
_MARKS = {"modelled": "slanted_lines", "inferred": "dots", "illustration": "crossed_lines"}


@dataclass(frozen=True)
class Portrait:
    png: bytes
    facts: dict[str, Any]


def compose(m: Modelling, candidate: Path, name: str = FOLDER) -> tuple[Path, AgentModel]:
    """The model with the candidate's parts in it, judged now. Kept until a part changes."""
    folder = m.folder / name
    parts = [p.model_dump(mode="json") for p in CandidateManifest.load(candidate).parts]
    said = json.dumps([rules.VERSION, m.run.model_sha256, m.run.labels_sha256, parts], sort_keys=True)
    made_from = hashlib.sha256(said.encode()).hexdigest()
    mark = folder / _MADE_FROM
    if mark.is_file() and mark.read_text(encoding="ascii") == made_from:
        return folder, AgentModel.load(folder)
    shutil.rmtree(folder, ignore_errors=True)
    record = merge(m.run, candidate, folder)
    mark.write_text(made_from, encoding="ascii")
    return folder, record


def _nodes(record: AgentModel, wanted: dict[str, tuple[str, str]]) -> dict[str, str]:
    """The name in the model of each (structure, part) that was asked for."""
    found = {}
    for i, (key, part) in wanted.items():
        structure = next((x for x in record.structures if x.key == key), None)
        if structure is None:
            raise NotShown("not_in_picture")
        handed_in = next((p for p in structure.parts if p.part == part), None)
        if handed_in is not None and handed_in.node:
            found[i] = handed_in.node
        elif part == MAIN:
            found[i] = key  # nothing was accepted, so the measured surface stands there
        else:
            raise NotShown("part_not_accepted")
    return found


def portrait(
    m: Modelling, candidate: Path, wanted: dict[str, tuple[str, str]], *,
    look: str, side: str, close: bool, image: Path | None = None,
) -> Portrait:  # fmt: skip
    """``wanted``: id to (structure, part). ``image``: original images, only for ``cutaway``, and
    only if whoever calls has seen the consent for it."""
    if not studio_present() or studio_run.find_blender() is None:
        raise NotShown("no_blender")
    folder, record = compose(m, candidate)
    nodes = _nodes(record, wanted)
    chosen = list(nodes.values())
    # A separate part alone shows nothing of where it belongs: its structure is lit and framed too,
    # and the part is told apart by its mark.
    framed = list(dict.fromkeys([*chosen, *(key for key, _ in wanted.values())]))
    around = _with_parts(_around(m, framed), record)
    job = s.LookJob(
        **model_files(m.run.path.resolve(), folder.resolve(), record), out_dir="to be named", width=_SIZE_PX,
        height=_SIZE_PX, samples=_SAMPLES, look=look,
        views=[VIEWS[side]],  # type: ignore[arg-type]
        focus=framed if look == "lantern" else [], close=framed if close else [], around=around,
        image=str(image.resolve()) if image else None,
    )  # fmt: skip
    png, _, made = _drawn(m, job)
    ids = {node: i for i, node in nodes.items()}
    of_key = {key: i for i, key in m.state.ids.items()}
    marks: dict[str, list[str]] = {}
    for structure in record.structures:
        for p in structure.parts:
            if p.node and p.decision in _MARKS:
                name = ids.get(p.node) or f"{of_key.get(structure.key, structure.key)} {p.part}"
                marks.setdefault(_MARKS[p.decision], []).append(name)
    main = {x.key: p for x in record.structures for p in x.parts if p.part == MAIN}
    fallen_back = [i for i, (key, part) in wanted.items() if part == MAIN and key in main
                   and main[key].node is None]  # fmt: skip
    left_out = look in ("apart", "cutaway")
    return Portrait(png, {
        "look": look, "seen_from": side, "framed_on": list(nodes) if close else None,
        "around_the_spine": ("left_out" if left_out else "faint") if around else None,
        "glowing": list(nodes) if look == "lantern" else None,
        "sides": {str(x["letter"]): x["x"] for x in made["letters"]},
        "scale_bar_mm": made["scale_bar_mm"], "marks": marks,
        "not_accepted_so_measured_is_drawn": fallen_back or None,
        "original_images_on_the_cut": image is not None if look == "cutaway" else None,
    })  # fmt: skip


def _around(m: Modelling, but: list[str]) -> list[str]:
    """In an exam of the spine: what is not the subject, unless it was asked for. As in the viewer."""
    drawn = set(m.run.shown()) - set(but)
    return [key for key in not_the_spine(m.run.path) if key in drawn]


def changed_parts(before: Path | None, now: Path) -> dict[tuple[str, str], str]:
    """(structure, part) of what differs between two candidates, and how. ``before`` None: the
    measured model, from which every part of a candidate differs."""
    then, there = (
        {} if c is None else {(p.key, p.part): p.sha256 for p in CandidateManifest.load(c).parts}
        for c in (before, now)
    )

    def how(k: tuple[str, str]) -> str:
        """A structure's own surface is always there: the measured one where no other was handed in."""
        if k in then and k in there:
            return "changed"
        if k[1] == MAIN:
            return "changed_from_measured" if k in there else "back_to_measured"
        return "added" if k in there else "taken_out"

    return {k: how(k) for k in sorted({*then, *there}) if then.get(k) != there.get(k)}


def side_by_side(
    m: Modelling, before: Path | None, now: Path, keys: list[str], *, side: str
) -> Portrait:
    """Two versions from the same place, framed on ``keys``, and the later one once more, coloured by
    how far its surfaces lie from those of the earlier one."""
    if not studio_present() or studio_run.find_blender() is None:
        raise NotShown("no_blender")
    models: list[tuple[Path | None, AgentModel | None]] = [(None, None), compose(m, now)]
    if before is not None:
        models[0] = compose(m, before, FOLDER_BEFORE)
    files = [model_files(m.run.path.resolve(), f and f.resolve(), r) for f, r in models]
    around = _around(m, keys)
    hide, close = (
        list(dict.fromkeys(n for _, r in models for n in _with_parts(names, r))) for names in (around, keys)
    )
    width, height = _ROW_PX
    job = s.CompareJob(
        **files[0], **{f"other_{k}": v for k, v in files[1].items()}, out_dir="to be named",
        width=width, height=height, samples=_SAMPLES, titled="before_and_now",
        views=[VIEWS[side]], close=close if len(close) <= MAX_CLOSE else [], hide=hide,  # type: ignore[arg-type]
    )  # fmt: skip
    png, drawn, made = _drawn(m, job)
    of_key = {key: i for i, key in m.state.ids.items()}
    return Portrait(png, {
        "seen_from": side, "sides": {str(x["letter"]): x["x"] for x in made["letters"]},
        "scale_bar_mm": made["scale_bar_mm"], "colours_end_at_mm": drawn["scale_ends_at_mm"],
        "framed_on": [of_key.get(k, k) for k in keys] or None,
        "not_accepted_so_not_drawn": [
            f"{of_key.get(x.key, x.key)} {p.part}"
            for x in models[1][1].structures for p in x.parts if p.node is None
        ] or None,
        "distance": {of_key[k]: v for k, v in drawn["distance"].items() if k in keys and k in of_key},
        "around_the_spine": "left_out" if around else None,
    })  # fmt: skip


def _drawn(m: Modelling, job: Any) -> tuple[bytes, dict[str, Any], dict[str, Any]]:
    """Checks and renders one job in a folder of its own: the picture, the record, its entry."""
    with tempfile.TemporaryDirectory(prefix="portrait-") as place:
        path = Path(place) / "job.json"
        job = job.model_copy(update={"out_dir": str(path.parent / "renders")})
        path.write_text(job.model_dump_json(exclude_none=True) + "\n", encoding="utf-8")
        try:
            accept(path)
            studio_run.render(path, TIMEOUT_S)
            return _made(path.parent / "renders", job)
        except subprocess.TimeoutExpired:
            raise NotShown("renderer_busy") from None
        except (studio_run.RenderFailed, JobRefused, OSError, ValueError, KeyError) as error:
            _keep_log(path.parent, m.folder, error)
            raise NotShown("renderer_failed") from None


def _made(renders: Path, job: Any) -> tuple[bytes, dict[str, Any], dict[str, Any]]:
    """The picture, if the record says that it is this job's and that no surface was moved."""
    record = json.loads((renders / RENDER_RECORD).read_text(encoding="utf-8"))
    if record["model_sha256"] != job.model_sha256 or record["geometry"]["unchanged"] is not True:
        raise ValueError("the record is not about this model")
    if sha256_file(job.model) != job.model_sha256:
        raise ValueError("the model changed while it was drawn")
    if job.template == "compare" and (
        record["other_model_sha256"] != job.other_model_sha256
        or record["other_geometry"]["unchanged"] is not True
        or sha256_file(job.other_model) != job.other_model_sha256
    ):
        raise ValueError("the record is not about these two models")
    (made,) = record["pictures"]
    if made["file"] != f"{job.views[0]}.png":
        raise ValueError("the record is about another view")
    return (renders / made["file"]).read_bytes(), record, made


def _keep_log(folder: Path, workspace: Path, error: Exception) -> None:
    """For the operator. The agent gets a code."""
    log = folder / "blender.log"
    said = log.read_bytes()[-20_000:] if log.is_file() else b""
    (workspace / "portrait.log").write_bytes(f"{type(error).__name__}: {error}\n".encode() + said)


__all__ = [
    "CANDIDATE", "LOOKS", "VIEWS", "Portrait", "changed_parts", "compose", "portrait", "side_by_side",
]  # fmt: skip
