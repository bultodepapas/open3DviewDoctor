"""A modelling workspace: one agent works on copies of a run's surfaces, step by step.

    FOLDER/workspace.json   which structures, the parts as they stand, every step
    FOLDER/parts/           the meshes that were kept
    FOLDER/steps/NNN/       what was run in each step, its verdict, the script if there was one
    FOLDER/not-kept/        per part the last result that did not stay, for whoever has to correct it
    FOLDER/candidate/       written by ``candidate()``: what the checks and the merge read

Every step runs on a fresh box. The box holds the measured surface, the label map of the one or
few structures concerned, and the parts as they stand, under neutral ids. It never holds the
images, a name, a path or anything about the study. What comes back is checked before it is kept.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.hashing import sha256_bytes, sha256_file
from trasluz.mesh import TriangleMesh, mesh_stats

from . import holdout, references, regions, sandbox
from .edges import edge_shift
from .measures import Numbers, edge_distance_mm
from .records import (
    MAIN,
    Basis,
    CandidateManifest,
    CandidatePart,
    HeldOut,
    PartVerdict,
    Role,
    Step,
    Worker,
    read_mesh,
    write_mesh,
)
from .room import Room
from .rules import REFERENCE_OPERATIONS, basis_of
from .rundir import RunFolder
from .verify import judge_mesh, run_image

STATE = "workspace.json"
NOT_KEPT = "not-kept"
#: Operations that build the surface from the outlines alone.
STARTS = ("rebuild", "fit_reference", "tube")
#: What is a part of its own beside the structure.
SEPARATE = ("bridge", "ghost", "completion", "inferred")
#: Bases that a part's agreement with is asked of, see ``studio/modeler/operations.py``, ``support``.
BASES = ("reference_shape", "symmetry", "above", "below")
CATALOGUE = sandbox.STUDIO / "operations.json"
#: What a dry run would have kept: (structure, part) to the role and the surface.
_Trial = dict[tuple[str, str], tuple[str, TriangleMesh]]


class StepRefused(ValueError):
    """The step did not run or gave nothing. ``code`` is one of the phrases' keys."""

    def __init__(self, code: str, detail: str = ""):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}" if detail else code)


class KeptPart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role
    file: str
    sha256: str
    history: list[Step]
    verdict: PartVerdict
    basis: Basis | None = None


class StepRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: int
    time: datetime = Field(default_factory=lambda: datetime.now(UTC))
    kind: Literal["operations", "script", "undo"]
    structure: str
    part: str
    decision: str
    reasons: list[str] = Field(default_factory=list)
    kept: bool


class Tested(BaseModel):
    """A hold-out test: how well a way of filling the gaps predicted slices it was not shown."""

    model_config = ConfigDict(extra="forbid")

    structure: str
    steps: list[Step]
    error_mm: float
    pipeline_error_mm: float | None
    regions: dict[str, tuple[float, float | None]] = Field(
        default_factory=dict,
        description="Of a vertebra: region to the same two errors within it. Empty: no clean split.",
    )


@dataclass(frozen=True)
class Beside:
    """What the answer to a step says beside its verdict. Not stored."""

    history: list[Step]
    before: Numbers
    """The numbers of the part as it was just before the step. Empty: there was none."""
    edge_mm: tuple[float | None, float | None] = (None, None)
    """Mean distance to the image's edges over all slices, before the step and after it."""


class State(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "0.1"
    made_by: str
    opened_by: str
    model_sha256: str | None
    labels_sha256: str
    ids: dict[str, str] = Field(description="Neutral id to structure key.")
    parts: dict[str, dict[str, KeptPart]] = Field(default_factory=dict)
    steps: list[StepRecord] = Field(default_factory=list)
    tests: list[Tested] = Field(default_factory=list)
    dry_runs: int = Field(default=0, description="Scripts that were run without keeping anything.")
    submissions: int = 0
    modellers: list[Worker] = Field(
        default_factory=list, description="Who made the steps. Empty: not known."
    )
    version: int | None = Field(
        default=None, description="Number of the version handed in last, see versions.py."
    )


@cache
def operations() -> dict[str, dict[str, Any]]:
    """The library, read as data from the workshop's own list."""
    return json.loads(CATALOGUE.read_text(encoding="utf-8"))["operations"]


@cache
def _source_hash() -> str:
    names = ("operations.py", "reference.py", "infer.py", "meshes.py", "blender.py")
    return sha256_bytes("".join(sha256_file(sandbox.STUDIO / n) for n in names).encode())


def _reads_edges(step: dict[str, Any]) -> bool:
    return bool(operations()[step["name"]].get("needs_image") or step["parameters"].get("edges"))


def _needs_room(step: dict[str, Any]) -> bool:
    return bool(operations()[step["name"]].get("needs_room"))


def _infers(step: dict[str, Any]) -> bool:
    return operations()[step["name"]]["makes"] == "inferred"


def _has_basis(step: dict[str, Any]) -> bool:
    """It takes the form of a part from something named, inside the scan or past its edge."""
    return operations()[step["name"]]["makes"] in ("inferred", "completion")


def _history(steps: list[dict[str, Any]]) -> list[Step]:
    return [
        Step(script=s["name"], sha256=_source_hash(), parameters=s["parameters"])
        for s in steps
        if s["name"] != "reset"
    ]


def _script_step(code: str) -> Step:
    return Step(script="script", sha256=sha256_bytes(code.encode()))


def checked(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Operations with every parameter filled in, or ``StepRefused`` naming what is wrong."""
    out = []
    for step in steps:
        rule = operations().get(step["name"])
        if rule is None:
            raise StepRefused("unknown_operation", step["name"])
        given, filled = dict(step.get("parameters") or {}), {}
        for name, p in rule["parameters"].items():
            value = given.pop(name, p["default"])
            if p["type"] == "choice":
                ok = value in p["of"]
            else:
                if p["type"] == "integer" and isinstance(value, float) and value.is_integer():
                    value = int(value)
                kinds = int if p["type"] == "integer" else (int, float)
                ok = isinstance(value, kinds) and not isinstance(value, bool)
                ok = ok and p["low"] <= value <= p["high"]
            if not ok:
                allowed = p.get("of") or f"{p['low']} to {p['high']}"
                raise StepRefused("bad_parameter", f"{step['name']}.{name}: {allowed}")
            filled[name] = value
        if given:
            raise StepRefused("bad_parameter", f"{step['name']}: no parameter {min(given)}")
        out.append({"name": step["name"], "parameters": filled})
    return out


class Modelling:
    """An open workspace. Not safe for two callers at once: the tools hold a lock."""

    #: Who is at work now. None: not known.
    worker: Worker | None = None

    def __init__(self, folder: str | Path, run: RunFolder):
        self.folder, self.run = Path(folder), run
        #: Of the last call: what is said beside each verdict, by (structure, part) …
        self.beside: dict[tuple[str, str], Beside] = {}
        #: … and what a script printed, also one that failed.
        self.printed = ""
        self.state = State.model_validate_json((self.folder / STATE).read_text(encoding="utf-8"))
        if self.state.labels_sha256 != run.labels_sha256 or self.state.model_sha256 != run.model_sha256:
            raise StepRefused("model_changed")

    @classmethod
    def create(
        cls, folder: str | Path, run: RunFolder, ids: dict[str, str], *, made_by: str, opened_by: str
    ) -> Modelling:
        folder = Path(folder)
        folder.mkdir(parents=True, mode=0o700)
        shown = set(run.shown())
        state = State(
            made_by=made_by,
            opened_by=opened_by,
            model_sha256=run.model_sha256,
            labels_sha256=run.labels_sha256,
            ids={i: k for i, k in ids.items() if k in shown},
        )
        (folder / STATE).write_text(state.model_dump_json(indent=1) + "\n", encoding="utf-8")
        return cls(folder, run)

    def save(self) -> None:
        path = self.folder / STATE
        temporary = path.with_suffix(".tmp")
        temporary.write_text(self.state.model_dump_json(indent=1) + "\n", encoding="utf-8")
        temporary.replace(path)

    def key(self, structure: str) -> str:
        try:
            return self.state.ids[structure]
        except KeyError:
            raise StepRefused("unknown_structure", structure) from None

    # -- the box --------------------------------------------------------------

    def _fill(self, box: Path, structures: list[str], job: dict[str, Any]) -> None:
        for name in ("in", "now", "out"):
            (box / name).mkdir()
        scene = {}
        for s in structures:
            key = self.key(s)
            e, mesh = self.run.evidence(key), self.run.measured(key)
            wants = [o for o in job.get("operations", []) if isinstance(o, dict)]
            more = {}
            if any(_reads_edges(o) for o in wants) and (shift := self._edge_shift(key)) is not None:
                more["edge_shift"] = shift
            shape = references.shape_for(key)
            # A script never gets the reference: what comes from it must be known to have done so.
            supporting = job["kind"] == "support"
            if shape and (supporting or any(o["name"] in REFERENCE_OPERATIONS for o in wants)):
                shutil.copyfile(shape, box / "in" / f"{s}.reference.npz")
            if supporting or any(_has_basis(o) for o in wants):
                more["paired"] = self.run.structure(key).side is not None
            if supporting or any(_infers(o) for o in wants):
                for which, other in references.neighbours(key, self.run.shown()).items():
                    write_mesh(self.run.measured(other), box / "in" / f"{s}.{which}.npz")
            roomy = any(_infers(o) or _needs_room(o) for o in wants)
            if supporting or job["kind"] == "script" or roomy:
                label = self.run.structure(key).label
                more |= Room.of(self.run.labels, label, self.run.slice_axis).for_the_box()
            np.savez(
                box / "in" / f"{s}.npz",
                points=mesh.points,
                triangles=mesh.triangles.astype(np.int32),
                mask=e.mask.data,
                outline=e.outline,
                affine=e.mask.affine,
                pixel_mm=e.pixel_mm,
                scan_ends=np.array(e.scan_ends),
                **more,
            )
            for part, kept in self.state.parts.get(s, {}).items():
                shutil.copyfile(self.folder / kept.file, box / "now" / f"{s}.{part}.npz")
            scene[s] = {"pixel_mm": e.pixel_mm, "interval_mm": e.interval_mm}
        text = json.dumps({"structures": scene, "units": "patient LPS mm"})
        (box / "in" / "scene.json").write_text(text, encoding="utf-8")
        (box / "job.json").write_text(json.dumps(job), encoding="utf-8")

    def _edge_shift(self, key: str) -> np.ndarray | None:
        """Distances from the outlines to the image's edges. The picture itself stays outside."""
        path = self.folder / "edges" / f"{key}.npy"
        if path.is_file():
            return np.load(path, allow_pickle=False)
        image = run_image(self.run)
        found = None if image is None else edge_shift(
            self.run.evidence(key), image, self.run.slice_axis
        )
        if found is not None:
            path.parent.mkdir(exist_ok=True)
            np.save(path, found)
        return found

    def _run(
        self, structures: list[str], job: dict[str, Any], script: str | None = None,
        asked: TriangleMesh | None = None,
    ):  # fmt: skip
        """Run one job in a fresh box. Returns the box's results; the caller removes the folder."""
        folder = tempfile.TemporaryDirectory(prefix="trasluz-box-")
        box = Path(folder.name)
        try:
            self._fill(box, structures, job)
            if asked is not None:
                write_mesh(asked, box / "in" / f"{structures[0]}.asked.npz")
            if script is not None:
                (box / "script.py").write_text(script, encoding="utf-8")
                self.printed = ""
                outcome = sandbox.run_script(box)
                self.printed = _said_by(outcome)
            else:
                wants = job.get("operations", [])
                needs = any(operations()[o["name"]]["needs_blender"] for o in wants)
                outcome = sandbox.run_library(box, needs)
            if outcome.status not in ("done", "failed"):
                raise StepRefused(outcome.status, outcome.used)
            path = box / "out" / "result.json"
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 1_000_000:
                raise StepRefused("workshop_failed")
            result = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            if not isinstance(result, dict) or result.get("ok") is not True:
                raise StepRefused(*_what_went_wrong(result))
        except BaseException:
            folder.cleanup()
            raise
        return folder, box, result, outcome

    # -- steps ----------------------------------------------------------------

    def apply(
        self,
        structure: str,
        steps: list[dict[str, Any]],
        *,
        part: str = MAIN,
        keep_modelled: bool = False,
    ) -> tuple[PartVerdict, bool]:
        """Run library operations on one structure, judge the result, keep it or not."""
        steps = checked(steps)
        makes = [operations()[s["name"]]["makes"] for s in steps]
        separate = [m for m in makes if m in SEPARATE]
        if separate and (len(steps) > 1 or part == MAIN):
            raise StepRefused("needs_own_part", steps[makes.index(separate[0])]["name"])
        before = self.state.parts.get(structure, {}).get(part)
        if part != MAIN and before is None and not separate:
            raise StepRefused("unknown_part", part)
        if part != MAIN and any(s["name"] in ("reset", *STARTS) for s in steps):
            raise StepRefused("needs_own_part", "an added part cannot become the structure itself")
        role = before.role if before else "surface"
        job = {
            "kind": "operations", "structure": structure, "part": part if before else MAIN,
            "save_as": part, "role": role, "operations": steps, "cases": ["full"],
        }  # fmt: skip
        folder, box, result, _ = self._run([structure], job)
        with folder:
            made = result["made"][0]
            mesh = read_mesh(box / "out" / f"{structure}.{part}.npz")
            history = [] if steps[0]["name"] in ("reset", *STARTS) else (
                list(before.history) if before else []
            )  # fmt: skip
            history += _history(steps)
            basis = before.basis if before else None
            if separate and _has_basis(steps[0]):
                basis = self._basis(structure, steps[0], result)
            return self._settle(
                "operations", structure, part, made["role"], mesh, history, keep_modelled,
                basis=basis,
            )  # fmt: skip

    def _basis(self, structure: str, step: dict[str, Any], result: dict[str, Any]) -> Basis:
        """What an operation took a part from. The numbers come from the library, not from an agent."""
        facts = (result.get("log") or [{}])[-1].get("facts") or {}
        key = self.key(structure)
        kind = operations()[step["name"]].get("basis") or step["parameters"]["basis"]
        shape = references.source_of(key) if kind == "reference_shape" else None
        which = step["parameters"].get("neighbour")
        return Basis(
            kind=kind,
            residual_mm=float(facts["residual_mm"]),
            scale=facts.get("scale"),
            neighbour=which,
            from_structure=references.neighbours(key, self.run.shown()).get(which),
            **{k: (shape or {}).get(k) for k in ("people", "source", "licence")},
        )

    def _agrees(
        self, structure: str, mesh: TriangleMesh, taken_from: str | None = None
    ) -> dict[str, float]:
        """How much of an inferred part each basis would put there too. Only the library is run."""
        folder, _, result, _ = self._run(
            [structure], {"kind": "support", "structure": structure, "taken_from": taken_from},
            asked=mesh,
        )  # fmt: skip
        with folder:
            said = result.get("support")
        if not isinstance(said, dict):
            raise StepRefused("workshop_failed")
        return {n: min(max(float(said[n]), 0.0), 100.0) for n in BASES if n in said}

    def script(
        self, code: str, structures: list[str], *, keep_modelled: bool = False, dry: bool = False
    ) -> tuple[list[tuple[str, PartVerdict, bool]], str]:
        """Run the agent's own code. Returns (structure, verdict, kept) per part, and its output.

        ``dry``: judge the parts and keep none. ``kept`` then says what would be kept. It is counted
        in ``dry_runs`` and is no step.
        """
        job = {"kind": "script", "cases": ["full"]}
        trial: _Trial | None = {} if dry else None
        try:
            folder, box, result, _ = self._run(structures, job, code)
        except StepRefused:
            self._count_dry(dry)
            raise
        self._count_dry(dry)
        out = []
        step = _script_step(code)
        with folder:
            for made in _made(result, structures):
                name, part, role = made["structure"], made["part"], made["role"]
                mesh = read_mesh(box / "out" / f"{name}.{part}.npz")
                before = self.state.parts.get(name, {}).get(part)
                history = [*(before.history if before else []), step]
                # Whatever a script says it rests on cannot be known: it was drawn.
                basis = Basis(kind="drawn") if role == "inferred" else None
                verdict, kept = self._settle(
                    "script", name, part, role, mesh, history, keep_modelled, code, basis, trial
                )
                out.append((name, verdict, kept))
        return out, self.printed

    def _count_dry(self, dry: bool) -> None:
        if dry:
            self.state.dry_runs += 1
            self.save()

    def _settle(
        self, kind, structure, part, role, mesh, history, keep_modelled, code=None, basis=None,
        trial: _Trial | None = None,
    ) -> tuple[PartVerdict, bool]:  # fmt: skip
        """``trial``: only say what would happen. It takes the parts that would have been kept."""
        if role == "inferred":
            basis = basis_of(basis, [h.script for h in history])
            if mesh_stats(mesh).watertight:
                basis = basis.model_copy(
                    update={"agrees": self._agrees(structure, mesh, basis.taken_from)}
                )
        same, others = [], []
        if role == "inferred":
            same, others = self._inferred_beside(structure, part, trial or {})
        verdict = judge_mesh(
            self.run, self.key(structure), part, role, mesh,
            history=history, held_out=self._held_out(structure, part, history), basis=basis,
            same=same, others=others,
        )  # fmt: skip
        # What is not measured is an estimate, a bridge too: it stays only if somebody asked for it.
        kept = verdict.decision == "measured" or (keep_modelled and verdict.decision != "rejected")
        self.beside[structure, part] = self._beside(structure, part, role, mesh, history)
        if trial is not None:
            if kept:
                trial[structure, part] = role, mesh
            return verdict, kept
        number = len(self.state.steps) + 1
        folder = self.folder / "steps" / f"{number:03d}"
        folder.mkdir(parents=True)
        (folder / "verdict.json").write_text(verdict.model_dump_json(indent=1), encoding="utf-8")
        steps = [h.model_dump() for h in history]
        (folder / "history.json").write_text(json.dumps(steps, indent=1), encoding="utf-8")
        if code is not None:
            (folder / "script.py").write_text(code, encoding="utf-8")
        if kept:
            parts = self.state.parts.setdefault(structure, {})
            if verdict.unchanged:
                parts.pop(part, None)
            else:
                file = f"parts/{structure}.{part}.{number:03d}.npz"
                sha = write_mesh(mesh, self.folder / file)
                parts[part] = KeptPart(
                    role=role, file=file, sha256=sha, history=history, verdict=verdict,
                    basis=verdict.basis,
                )  # fmt: skip
        self._set_aside(structure, part, None if kept else (role, mesh, verdict))
        self._log(kind, structure, part, verdict.decision, verdict.reasons, kept)
        return verdict, kept

    def _set_aside(
        self, structure: str, part: str, tried: tuple[Role, TriangleMesh, PartVerdict] | None
    ) -> None:
        """Keep the last result that did not stay, or forget it once another one did."""
        place = self.folder / NOT_KEPT / f"{structure}.{part}"
        said, shape = (place.with_name(f"{place.name}{end}") for end in (".json", ".npz"))
        said.unlink(missing_ok=True)
        if tried is None:
            shape.unlink(missing_ok=True)
            return
        role, mesh, verdict = tried
        place.parent.mkdir(exist_ok=True)
        record = {"role": role, "sha256": write_mesh(mesh, shape), "verdict": verdict.model_dump(mode="json")}
        said.write_text(json.dumps(record) + "\n", encoding="utf-8")

    def not_kept(self, structure: str, part: str) -> tuple[TriangleMesh, Role, PartVerdict] | None:
        """The last result of a part, if it did not stay. It is in no version and in no candidate."""
        path = self.folder / NOT_KEPT / f"{structure}.{part}.json"
        if not path.is_file():
            return None
        said = json.loads(path.read_text(encoding="utf-8"))
        mesh = read_mesh(path.with_suffix(".npz"), said["sha256"])
        return mesh, said["role"], PartVerdict.model_validate(said["verdict"])

    def _beside(
        self, structure: str, part: str, role: str, mesh: TriangleMesh, history: list[Step]
    ) -> Beside:
        """The part before this step, in the same numbers, and both against the image's edges."""
        key, was = self.key(structure), self.state.parts.get(structure, {}).get(part)
        if role not in ("surface", "estimate"):
            return Beside(history, dict(was.verdict.numbers) if was and was.role == role else {})
        if was:
            before, numbers = read_mesh(self.folder / was.file, was.sha256), was.verdict.numbers
        else:
            before, numbers = self.run.measured(key), self.run.numbers(key)
        image = run_image(self.run)
        if image is None or not mesh_stats(mesh).watertight:
            return Beside(history, dict(numbers))
        edges = tuple(edge_distance_mm(m, image, self.run.slice_axis) for m in (before, mesh))
        return Beside(history, dict(numbers), edges)

    def _inferred_beside(
        self, structure: str, part: str, trial: _Trial | None = None
    ) -> tuple[list[TriangleMesh], list[TriangleMesh]]:
        """The inferred parts that are kept already: of this structure, and of all others. Those of
        a ``trial`` count as kept."""
        there = {
            (s, name): (item.role, item)
            for s, kept in self.state.parts.items() for name, item in kept.items()
        } | (trial or {})  # fmt: skip
        same, others = [], []
        for at, (role, item) in there.items():
            if role == "inferred" and at != (structure, part):
                found = item if isinstance(item, TriangleMesh) else (
                    read_mesh(self.folder / item.file, item.sha256)
                )  # fmt: skip
                (same if at[0] == structure else others).append(found)
        return same, others

    def sign(self) -> None:
        """Note who is at work as one of those who made this version."""
        if self.worker is not None:
            self.worker.note_in(self.state.modellers)

    def _log(self, kind, structure, part, decision, reasons, kept) -> None:
        self.sign()
        self.state.steps.append(
            StepRecord(
                number=len(self.state.steps) + 1, kind=kind, structure=structure, part=part,
                decision=decision, reasons=reasons, kept=kept,
            )
        )  # fmt: skip
        self.save()

    def drop(self, structure: str, part: str = MAIN) -> bool:
        """Back to the measured surface (``main``), or remove an added part."""
        self.key(structure)
        removed = self.state.parts.get(structure, {}).pop(part, None)
        self._set_aside(structure, part, None)
        if removed is not None:
            self._log("undo", structure, part, "reset", [], True)
        return removed is not None

    # -- the hold-out test ----------------------------------------------------

    def hold_out(
        self, structure: str, steps: list[dict[str, Any]] | None = None, code: str | None = None
    ) -> tuple[holdout.Score | None, holdout.Score | None]:
        """(this way, the pipeline's way): error at slices that neither was shown."""
        e = self.run.evidence(self.key(structure))
        if len(e.slices) < holdout.MIN_SLICES:
            raise StepRefused("too_few_slices")
        cases = [f"hold{p}" for p in holdout.PHASES]
        if code is None:
            steps = checked(steps or [])
            if not steps or steps[0]["name"] not in STARTS:
                raise StepRefused("start_with_rebuild")
            job = {
                "kind": "operations", "structure": structure, "part": MAIN, "save_as": MAIN,
                "role": "surface", "operations": steps, "cases": cases,
            }  # fmt: skip
            folder, box, _, _ = self._run([structure], job)
        else:
            folder, box, _, _ = self._run([structure], {"kind": "script", "cases": cases}, code)
        with folder:
            ours = [
                read_mesh(box / "out" / f"{structure}.{MAIN}.hold{p}.npz") for p in holdout.PHASES
            ]
        where = regions.of_vertebra(self.run, self.key(structure)) or {}
        made, by_region = holdout.compare_regions(e, lambda p: ours[holdout.PHASES.index(p)], where)
        pipeline, theirs = self._pipeline_scores(structure, where)
        if made is not None:
            self.state.tests.append(
                Tested(
                    structure=structure,
                    steps=_history(steps) if code is None else [_script_step(code)],
                    error_mm=made.error_mm,
                    pipeline_error_mm=None if pipeline is None else pipeline.error_mm,
                    regions={
                        n: (s.error_mm, theirs[n].error_mm if n in theirs else None)
                        for n, s in by_region.items()
                    },
                )
            )
            self.save()
        return made, pipeline

    def history_of(self, structure: str, part: str = MAIN) -> list[Step]:
        """What made the last result of this part, kept or not."""
        for s in reversed(self.state.steps):
            if (s.structure, s.part) == (structure, part) and s.kind != "undo":
                path = self.folder / "steps" / f"{s.number:03d}" / "history.json"
                return [Step(**h) for h in json.loads(path.read_text(encoding="utf-8"))]
        return []

    def tested(self, structure: str, history: list[Step]) -> Tested | None:
        """The test of the way a part was filled: of its first steps, as many as were tested."""
        fitting = [
            t for t in self.state.tests
            if t.structure == structure and history[: len(t.steps)] == t.steps
        ]  # fmt: skip
        return max(reversed(fitting), key=lambda t: len(t.steps), default=None)

    def _held_out(self, structure: str, part: str, history: list[Step]) -> HeldOut | None:
        test = self.tested(structure, history) if part == MAIN else None
        return test and HeldOut(error_mm=test.error_mm, pipeline_error_mm=test.pipeline_error_mm)

    def _pipeline_scores(
        self, structure: str, where: dict[str, np.ndarray]
    ) -> tuple[holdout.Score | None, dict[str, holdout.Score]]:
        path = self.folder / "holdout.json"
        known = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        value = known.get(structure)
        # A workspace from before there were regions holds the first figure alone.
        if structure not in known or (value is not None and where and len(value) < 3):
            e = self.run.evidence(self.key(structure))
            found, parts = holdout.compare_regions(
                e,
                lambda p: holdout.pipeline_surface(
                    e, p, self.run.model_resolution_mm, reach=self.run.reach(self.key(structure))
                ),
                where,
            )
            value = None if found is None else [
                found.error_mm, found.slices, {n: [s.error_mm, s.slices] for n, s in parts.items()}
            ]  # fmt: skip
            known[structure] = value
            path.write_text(json.dumps(known), encoding="utf-8")
        if value is None:
            return None, {}
        parts = value[2] if len(value) > 2 else {}
        return holdout.Score(*value[:2]), {n: holdout.Score(*s) for n, s in parts.items()}

    # -- handing in -------------------------------------------------------------

    def candidate(self, name: str = "candidate", *, submission: int | None = None) -> Path:
        """Write the parts that differ from the measured model as a candidate folder."""
        folder = self.folder / name
        shutil.rmtree(folder, ignore_errors=True)
        (folder / "meshes").mkdir(parents=True)
        parts = []
        for structure, kept in sorted(self.state.parts.items()):
            for part, item in sorted(kept.items()):
                file = f"meshes/{structure}.{part}.npz"
                shutil.copyfile(self.folder / item.file, folder / file)
                parts.append(
                    CandidatePart(
                        key=self.key(structure), part=part, role=item.role, file=file,
                        sha256=item.sha256, history=item.history,
                        held_out=self._held_out(structure, part, item.history),
                        reference=references.source_of(self.key(structure))
                        if {s.script for s in item.history} & set(REFERENCE_OPERATIONS) else None,
                        basis=item.basis,
                    )
                )  # fmt: skip
        judged = [s.kept for s in self.state.steps if s.kind != "undo"]
        CandidateManifest(
            made_by=self.state.made_by, model_sha256=self.state.model_sha256, parts=parts,
            modellers=self.state.modellers, steps=len(judged), steps_kept=sum(judged),
            submission=submission,
        ).save(folder)  # fmt: skip
        return folder


def _what_went_wrong(result: Any) -> tuple[str, str]:
    """The workshop's own words are untrusted: only their kind and a line number are passed on."""
    if not isinstance(result, dict):
        return "workshop_failed", ""
    if isinstance(result.get("refused"), str):
        return "operation_refused", _printed(result["refused"])[:300]
    line, name = result.get("line"), str(result.get("error", ""))
    if name in ("MemoryError", "_ArrayMemoryError"):
        return "memory_limit", _printed(str(result.get("message", "")))[:300]
    if not name.isidentifier():
        return "workshop_failed", ""
    where = f" in line {line}" if isinstance(line, int) else ""
    return "script_error", _printed(f"{name}{where}: {result.get('message', '')}")[:400]


def _made(result: dict[str, Any], structures: list[str]) -> list[dict[str, str]]:
    """The parts a script says it saved, with every field checked."""
    made = result.get("made")
    if not isinstance(made, list) or not 0 < len(made) <= 40:
        raise StepRefused("nothing_saved")
    for m in made:
        try:
            part = CandidatePart(key="x", part=m["part"], role=m["role"], file="x", sha256="x")
        except (KeyError, TypeError, ValueError):
            raise StepRefused("workshop_failed") from None
        if part.role == "completion":
            raise StepRefused("only_from_reference")
        if m.get("structure") not in structures:
            raise StepRefused("unknown_structure", "a structure this script was not given")
        if (part.part == MAIN) != (part.role in ("surface", "estimate")):
            raise StepRefused("needs_own_part", part.role)
    return made


#: Of what a script printed, this many signs are passed on: the last ones.
MAX_PRINTED = 2000
#: Its banner, and its log lines such as "00:00.070  system.path  | WARNING ...".
_BLENDER_SAYS = re.compile(
    r"Blender |Read prefs|found bundled|Info:|Warning:|\d+:\d\d\.\d{3} +[\w.]+ +\| "
)


def _said_by(outcome: sandbox.Outcome) -> str:
    """The end of what a script printed, and a line that says so if there was more."""
    text = _printed(outcome.log)
    if not outcome.cut and len(text) < MAX_PRINTED:
        return text
    return f"(cut: these are the last {MAX_PRINTED} signs at most)\n{text}"


def _printed(text: str) -> str:
    """What a program printed, without control characters, Blender's banner or anything path-like."""
    lines = []
    for line in text.splitlines():
        plain = "".join(c for c in line if c.isprintable())
        if _BLENDER_SAYS.match(plain):
            continue
        words = ["(path)" if w.count("/") > 1 or w.startswith("/") else w for w in plain.split(" ")]
        lines.append(" ".join(words))
    return "\n".join(line for line in lines if line.strip())[-MAX_PRINTED:]
