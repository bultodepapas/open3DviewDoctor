"""Read two run folders and measure what differs. Nothing is written into them.

Surfaces are compared with the code of gate 5 (``trasluz.mesh.distance``), sampled as gate 5
samples them, and in both directions: a piece that only one run has shows in one of them only.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cached_property
from pathlib import Path

import numpy as np

from trasluz import __version__
from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.gates import GateResult, Outcome
from trasluz.core.hashing import sha256_file, sidecar_path, verify_sidecar
from trasluz.core.making import MAKING_KEY, RUN_NAME, Images, Making, Setting
from trasluz.core.report import FidelityReport, StructureReport
from trasluz.core.structures import State
from trasluz.export import read_glb
from trasluz.ingest import RECORD_NAME, StudyRecord
from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import Distances, one_way
from trasluz.mesh.store import MANIFEST_NAME
from trasluz.modeler.merge import AGENT_GLB, AGENT_RECORD, AgentModel
from trasluz.modeler.records import MAIN
from trasluz.modeler.rundir import RunFolder
from trasluz.modeler.versions import AGENT_FOLDER, versions
from trasluz.run import REPORT_NAME, images_of

from .records import (
    AgentDecision,
    AgentPart,
    AgentsCompared,
    AgentSide,
    CheckDiffers,
    Comparison,
    Difference,
    HowMade,
    In,
    RunSide,
    StructureCompared,
    StructureSide,
    SurfaceDistance,
    Surfaces,
)

LABELS = "segment/labels.nii.gz"
#: As in gate 5: triangles with a side longer than this many voxel sides are divided.
_SAMPLE_SIDES = 1.5
#: Two grids are one grid if no term of their affines differs by more. In mm.
_SAME_MM = 1e-3


class NotComparable(ValueError):
    """The two folders cannot be compared. The text says why, and holds no path."""


def compare_runs(
    folder_a: str | Path,
    folder_b: str | Path,
    *,
    other_study: bool = False,
    agent_versions: tuple[int, int] | None = None,
) -> Comparison:
    """Compare two finished run folders. The same folder twice compares two agents' versions of it.

    ``agent_versions``: which of the versions handed in to take for A and for B. Without it the
    current one of each. Raises :class:`NotComparable` for a run without a report or without that
    version, and for two runs that were not made from the same images unless ``other_study`` is set.
    """
    a, b = _Run.read(folder_a, "A"), _Run.read(folder_b, "B")
    for run, name, number in zip((a, b), "AB", agent_versions or (), strict=False):
        run.take_version(name, number)
    images_differ = _images_differ(a.images, b.images)
    if images_differ and not other_study:
        raise NotComparable(images_differ)
    side = _SAMPLE_SIDES * max(r.report.acquisition.largest_voxel_side_mm for r in (a, b))
    keys = list(dict.fromkeys([*a.structures, *b.structures]))
    return Comparison(
        compared_at=datetime.now(UTC),
        program_version=__version__,
        same_images=images_differ is None,
        images_differ=images_differ,
        same_label_map=a.labels_sha256 is not None and a.labels_sha256 == b.labels_sha256,
        sample_side_mm=side,
        a=a.side(),
        b=b.side(),
        how_made=_how_made(a, b),
        study_checks=_checks(a.report.study_gates, b.report.study_gates),
        structures=[_structure(key, a, b, side) for key in keys],
        agents=_agents(a, b, side),
    )


def images_differ(folder_a: str | Path, folder_b: str | Path) -> str | None:
    """How the images of two runs differ, or None: they were made from the same ones."""
    return _images_differ(_Run.read(folder_a, "A").images, _Run.read(folder_b, "B").images)


# -- one run ---------------------------------------------------------------------


@dataclass
class _Run:
    path: Path
    ended: dict
    report: FidelityReport
    making: Making | None
    #: Which of the versions handed in, and its folder. None: the current one.
    version: int | None = None
    agent_folder: Path | None = None

    def take_version(self, name: str, number: int) -> None:
        found = versions(self.path)
        if number not in found:
            has = ", ".join(map(str, found)) or "none"
            raise NotComparable(f"Run {name} has no agent's version {number}. It has: {has}.")
        self.version, self.agent_folder = number, found[number]

    @classmethod
    def read(cls, folder: str | Path, name: str) -> _Run:
        path, ended = Path(folder), {}
        if (path / RUN_NAME).is_file():
            ended = json.loads(_checked(path / RUN_NAME).read_text(encoding="utf-8"))
        if not (path / REPORT_NAME).is_file():
            how = f"ended as '{ended['status']}'" if "status" in ended else "is not in its folder"
            raise NotComparable(f"Run {name} {how}: there is no fidelity report to compare.")
        said = ended.get(MAKING_KEY)
        return cls(
            path=path,
            ended=ended,
            report=FidelityReport.load(_checked(path / REPORT_NAME)),
            making=None if said is None else Making.model_validate(said),
        )

    @cached_property
    def structures(self) -> dict[str, StructureReport]:
        return {s.key: s for s in self.report.structures}

    @cached_property
    def images(self) -> Images:
        if self.making and self.making.images:
            return self.making.images
        record, stack = self.path / "ingest" / RECORD_NAME, self.ended.get("stack_id")
        if stack and record.is_file():
            return images_of(*StudyRecord.load(_checked(record)).stack(stack))
        source, acquisition = self.report.source[0], self.report.acquisition
        return Images(
            modality=source.modality,
            series_sha256=source.sha256,
            shape=acquisition.shape,
            voxel_size_mm=acquisition.voxel_size_mm,
        )

    @cached_property
    def labels_sha256(self) -> str | None:
        path = self.path / LABELS
        return sha256_file(path) if path.is_file() else None

    @cached_property
    def surfaces(self) -> dict[str, str]:
        """Structures with a display mesh, and its hash. Empty for a run that a gate stopped."""
        if self.labels_sha256 is None or not (self.path / "mesh" / MANIFEST_NAME).is_file():
            return {}
        return {m.structure.key: m.display_sha256 for m in self._folder.manifest.meshes}

    @cached_property
    def _folder(self) -> RunFolder:
        return RunFolder(self.path)

    def mesh(self, key: str) -> TriangleMesh:
        """The display mesh, checked against its hash."""
        return self._folder.measured(key)

    @cached_property
    def agent(self) -> AgentModel | None:
        folder = self.agent_folder or self.path / AGENT_FOLDER
        return AgentModel.load(folder) if (folder / AGENT_RECORD).is_file() else None

    @cached_property
    def _agent_nodes(self):
        return read_glb((self.agent_folder or self.path / AGENT_FOLDER) / AGENT_GLB)[0]

    def agent_mesh(self, node: str) -> TriangleMesh:
        found = self._agent_nodes[node]
        return TriangleMesh(gltf_m_to_lps_mm(found.points), found.triangles)

    def side(self) -> RunSide:
        found = [s.state for s in self.report.structures]
        return RunSide(
            run_id=self.making and self.making.run_id,
            recipe_sha256=self.making and self.making.recipe_sha256,
            status=self.ended.get("status", "not recorded"),
            reported_at=self.report.created_at,
            program_version=self.report.pipeline_version,
            states={state: found.count(state) for state in State},
            seconds=self.ended.get("seconds", {}),
            machine=self.making and self.making.machine,
        )


def _checked(path: Path) -> Path:
    if sidecar_path(path).exists():
        verify_sidecar(path)
    return path


def _images_differ(a: Images, b: Images) -> str | None:
    """None if both runs were made from the same images."""
    if a.volume_sha256 is not None and a.volume_sha256 == b.volume_sha256:
        return None  # the same voxels in the same place, however the files were packed
    if a.series_sha256 != b.series_sha256:
        return "The runs were not made from the same images: the files of the series differ."
    grids = [(i.affine_lps, i.voxel_size_mm) for i in (a, b)]
    use = 0 if all(g[0] is not None for g in grids) else 1
    one, two = (np.array(g[use], dtype=float) for g in grids)
    if a.shape != b.shape or one.shape != two.shape or not np.allclose(one, two, atol=_SAME_MM):
        return "The runs were made from two different stacks of the same series: the grids differ."
    return None


# -- how they were made ----------------------------------------------------------


def how_made(folder_a: str | Path, folder_b: str | Path) -> HowMade | None:
    """Only what was made differently, for two runs that need not have a model or even have ended
    well. Reads no surface. None: one of them left neither a record nor a report."""
    folders = [Path(folder_a), Path(folder_b)]
    a, b = (Making.of_run(f) if (f / RUN_NAME).is_file() else None for f in folders)
    if a and b:
        return _from_records(a, b)
    if not all((f / REPORT_NAME).is_file() for f in folders):
        return None
    return _from_reports(*(FidelityReport.load(_checked(f / REPORT_NAME)) for f in folders))


def _how_made(a: _Run, b: _Run) -> HowMade:
    if a.making and b.making:
        return _from_records(a.making, b.making)
    return _from_reports(a.report, b.report)


def _from_records(a: Making, b: Making) -> HowMade:
    return HowMade(
        taken_from="making",
        same_recipe=a.recipe_sha256 == b.recipe_sha256,
        differences=_differences(dict(_fields(a, b)), dict(_fields(b, a))),
    )


def _from_reports(a: FidelityReport, b: FidelityReport) -> HowMade:
    said = [dict(_from_report(r)) for r in (a, b)]
    return HowMade(taken_from="report", same_recipe=None, differences=_differences(*said))


def _differences(a: dict[str, Setting], b: dict[str, Setting]) -> list[Difference]:
    found = []
    for name in dict.fromkeys([*a, *b]):
        where: In = "both" if name in a and name in b else "a" if name in a else "b"
        if where != "both" or a[name] != b[name]:
            found.append(Difference(field=name, a=a.get(name), b=b.get(name), present_in=where))
    return found


def _fields(making: Making, other: Making) -> Iterator[tuple[str, Setting]]:
    """Every field that says how a run was made. Not when, not its id, not how long it took.

    What a stage noted for one structure is listed only if the other run noted that structure
    there too: that a structure is missing altogether is said once, further down.
    """
    program = making.program.model_dump(mode="json", exclude={"libraries"})
    yield from ((f"program.{k}", v) for k, v in program.items())
    yield from ((f"program.libraries.{k}", v) for k, v in making.program.libraries.items())
    if making.images:
        images = making.images.model_dump(mode="json", exclude={"affine_lps"})
        yield from ((f"images.{k}", v) for k, v in images.items())
        for n, row in enumerate(making.images.affine_lps or []):
            yield f"images.affine_lps.{n}", row
    theirs = {s.name: s.structures for s in other.stages}
    for stage in making.stages:
        yield f"{stage.name}.ran", True
        yield from ((f"{stage.name}.{k}", v) for k, v in stage.settings.items())
        for key, settings in stage.structures.items():
            if key in theirs.get(stage.name, {}):
                yield from ((f"{stage.name}.{key}.{k}", v) for k, v in settings.items())
    for gate in making.gates:
        name = f"gate_{gate.gate}"
        yield f"{name}.ran", gate.ran
        yield f"{name}.checks", gate.checks
        yield from ((f"{name}.limits.{k}", v) for k, v in gate.limits.items())
    yield from ((f"machine.{k}", v) for k, v in making.machine.model_dump(mode="json").items())


def _from_report(report: FidelityReport) -> Iterator[tuple[str, Setting]]:
    yield "program.version", report.pipeline_version
    for tool in report.tools:
        name = f"tools.{tool.name}"
        yield f"{name}.version", tool.version
        yield f"{name}.checksum", tool.checksum
        yield from ((f"{name}.{k}", v) for k, v in tool.parameters.items())


# -- what came out ---------------------------------------------------------------


def _structure(key: str, a: _Run, b: _Run, side: float) -> StructureCompared:
    ours, theirs = a.structures.get(key), b.structures.get(key)
    if ours is None or theirs is None:
        return StructureCompared(
            key=key, present_in="b" if ours is None else "a", a=_said(ours), b=_said(theirs)
        )
    change = share = None
    if ours.volume_mm3 is not None and theirs.volume_mm3 is not None:
        change = theirs.volume_mm3 - ours.volume_mm3
        share = 100 * change / ours.volume_mm3 if ours.volume_mm3 else None
    surfaces = None
    if key in a.surfaces and key in b.surfaces:
        same = a.surfaces[key] == b.surfaces[key]
        surfaces = _SAME if same else _between(a.mesh(key), b.mesh(key), side)
    return StructureCompared(
        key=key,
        present_in="both",
        a=_said(ours),
        b=_said(theirs),
        volume_difference_mm3=change,
        volume_difference_pct=share,
        surfaces=surfaces,
        checks=_checks(ours.gates, theirs.gates),
    )


def _said(s: StructureReport | None) -> StructureSide | None:
    if s is None:
        return None
    return StructureSide(state=s.state, tier=s.tier, volume_mm3=s.volume_mm3, round_trip=s.mesh)


def _distance(d: Distances) -> SurfaceDistance:
    return SurfaceDistance(mean_mm=d.mean, p95_mm=d.p95, max_mm=d.max)


_NONE = SurfaceDistance(mean_mm=0.0, p95_mm=0.0, max_mm=0.0)
_SAME = Surfaces(identical=True, a_to_b=_NONE, b_to_a=_NONE)


def _between(a: TriangleMesh, b: TriangleMesh, side: float) -> Surfaces:
    if np.array_equal(a.points, b.points) and np.array_equal(a.triangles, b.triangles):
        return _SAME
    return Surfaces(
        identical=False,
        a_to_b=_distance(one_way(a, b, side)),
        b_to_a=_distance(one_way(b, a, side)),
    )


def _checks(a: list[GateResult], b: list[GateResult]) -> list[CheckDiffers]:
    def outcomes(gates: list[GateResult]) -> dict[tuple[int, str], list[Outcome]]:
        found: dict[tuple[int, str], list[Outcome]] = {}
        for g in gates:
            found.setdefault((g.gate, g.check), []).append(g.outcome)
        return {name: sorted(said, key=lambda o: o.value) for name, said in found.items()}

    ours, theirs = outcomes(a), outcomes(b)
    return [
        CheckDiffers(gate=n[0], check=n[1], a=ours.get(n, []), b=theirs.get(n, []))
        for n in dict.fromkeys([*ours, *theirs])
        if ours.get(n) != theirs.get(n)
    ]


# -- versions that an agent worked on --------------------------------------------


def _agents(a: _Run, b: _Run, side: float) -> AgentsCompared | None:
    if a.agent is None and b.agent is None:
        return None
    sides = [_agent_side(r, side) for r in (a, b)]
    said = [{(p.key, p.part): p.decision for p in s.parts} if s else {} for s in sides]
    between = {}
    if a.agent and b.agent:
        own = [{s.key: s.shown for s in r.agent.structures} for r in (a, b)]
        for key in own[0].keys() & own[1].keys():
            if "agent" in (own[0][key], own[1][key]):
                between[key] = _between(a.agent_mesh(key), b.agent_mesh(key), side)
    return AgentsCompared(
        a=sides[0],
        b=sides[1],
        decisions=[
            AgentDecision(key=k, part=p, a=said[0].get((k, p)), b=said[1].get((k, p)))
            for k, p in dict.fromkeys([*said[0], *said[1]])
        ],
        between=dict(sorted(between.items())),
    )


def _agent_side(run: _Run, side: float) -> AgentSide | None:
    made = run.agent
    if made is None:
        return None
    model = run.path / made.measured_model
    fits = model.is_file() and sha256_file(model) == made.measured_model_sha256

    def part(key: str, p) -> AgentPart:
        measured = None
        if fits and p.node is not None and p.part == MAIN and key in run.surfaces:
            measured = _between(run.mesh(key), run.agent_mesh(p.node), side)
        return AgentPart(
            key=key,
            part=p.part,
            role=p.role,
            decision=p.decision,
            tier=p.tier,
            state=p.state,
            steps=len(p.history),
            from_measured=measured,
        )

    return AgentSide(
        made_by=made.made_by,
        rules_version=made.rules_version,
        audit=made.audit,
        changed=made.changed,
        of_this_model=fits,
        counts=dict(made.counts),
        parts=[part(s.key, p) for s in made.structures for p in s.parts],
        version=run.version or made.version,
        modellers=made.modellers,
        auditors=made.auditors,
        steps=made.steps,
        steps_kept=made.steps_kept,
        submission=made.submission,
        audit_rounds=made.audit_rounds,
    )
