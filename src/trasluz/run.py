"""From a study to a verified model: the stages in order, and the fidelity report.

    result = run_study("study-folder/", "out/")

Works with no language model, no Blender and no network. The only step that needs a
GPU is segmentation, and a label map made elsewhere can be given in its place.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np

from . import __version__
from .core.gates import GateResult, Outcome
from .core.hashing import HashMismatch, sha256_file, write_sidecar
from .core.report import (
    Acquisition,
    FidelityReport,
    SourceSeries,
    StructureReport,
    ToolRecord,
)
from .core.structures import State, Structure, StructureTable, Tier, lowest_tier
from .core.volume import load_nifti
from .explain import FactsError, explain
from .export import GlbStructure, write_glb
from .ingest import ingest_study
from .mesh import build_meshes, save_mesh_set
from .triage import triage
from .verify.anatomy import check_anatomy, cut_off_structures, structure_state
from .verify.orientation import check_orientation
from .verify.roundtrip import check_roundtrip

Status = Literal["complete", "stopped", "refused"]

#: The segmentation task used when none is named.
DEFAULT_TASK = {"CT": "total", "MR": "total_mr"}

#: Above this largest voxel side a structure cannot be tier A (docs/accuracy-and-verification.md).
TIER_A_MAX_VOXEL_MM = 1.25

REPORT_NAME = "fidelity-report.json"
GLB_NAME = "model.glb"


@dataclass
class RunResult:
    status: Status
    reason: str
    out_dir: Path
    report_path: Path | None = None
    glb_path: Path | None = None
    stack_id: str | None = None
    states: dict[str, int] = field(default_factory=dict)
    seconds: dict[str, float] = field(default_factory=dict)

    @property
    def exit_code(self) -> int:
        return {"complete": 0, "stopped": 2, "refused": 3}[self.status]


def run_study(
    source: str | Path,
    out_dir: str | Path,
    *,
    task: str | None = None,
    labels_path: str | Path | None = None,
    table_path: str | Path | None = None,
    stack_id: str | None = None,
    second_reader: bool = True,
    allow_preview: bool = True,
) -> RunResult:
    """Run every stage on ``source`` (a folder, a ZIP or a NIfTI file).

    ``labels_path`` and ``table_path`` supply a label map on the grid of the chosen
    stack, and its structure table, instead of running a segmentation model. A hard
    gate that fails stops the run: nothing is corrected automatically.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    clock = _Clock()

    # 1 and 2: read the study, check its geometry, choose what to build from.
    study = ingest_study(source, out / "ingest", second_reader=second_reader)
    choice = triage(study)
    clock.lap("ingest")
    chosen = stack_id or choice.primary
    if chosen is None:
        return RunResult("refused", choice.reason, out, seconds=clock.laps)
    series, stack = study.stack(chosen)
    if not stack.usable or stack.volume_file is None:
        failed = [g.message for g in stack.gates if g.stops_pipeline]
        reason = "; ".join(failed) or "the chosen stack is not usable"
        return RunResult("refused", reason, out, stack_id=chosen, seconds=clock.laps)

    volume_path = out / "ingest" / stack.volume_file
    if stack.volume_sha256 and sha256_file(volume_path) != stack.volume_sha256:
        raise HashMismatch(f"{volume_path} changed after it was written")
    image = load_nifti(volume_path)
    best = _best_tier(choice.best_possible_tier, stack.tier_cap, stack.largest_voxel_side_mm)

    # 4: segmentation, or a label map made elsewhere.
    tools = [ToolRecord(name=n, version=v, role="reader") for n, v in sorted(study.readers.items())]
    preview: list[GateResult] = []
    if labels_path is not None:
        if table_path is None:
            raise ValueError("a label map needs its structure table")
        label_map = load_nifti(labels_path)
        table = StructureTable.load(table_path)
        tools.append(
            ToolRecord(name="label map supplied by the caller", version="-", role="segmentation")
        )
    else:
        from .segment import segment  # imported late: needs the lab's settings

        name = task or DEFAULT_TASK.get(series.modality)
        if name is None:
            return RunResult(
                "refused",
                f"no segmentation task is defined for modality {series.modality!r}",
                out,
                stack_id=chosen,
                seconds=clock.laps,
            )
        done = segment(volume_path, out / "segment", name, allow_preview=allow_preview)
        label_map, table = done.label_map, done.table
        labels_path = done.label_map_path
        preview = done.preview_gates()
        tools.append(done.tool)
    clock.lap("segment")
    if not label_map.same_grid(image):
        raise ValueError("the label map is not on the grid of the image")

    # Gates 2 and 3.
    orientation = check_orientation(label_map, table)
    anatomy = check_anatomy(label_map, table, image, series.modality)
    present = [s for s in table.structures if np.any(label_map.data == s.label)]
    unverified = _laterality_unverified(orientation, present)
    clock.lap("gates_2_3")
    stopped = [g for g in [*study.study_gates, *stack.gates, *orientation] if g.stops_pipeline]

    # 5: meshes and gate 5. Skipped when a hard gate has already stopped the study.
    meshes = None
    roundtrip: dict[str, object] = {}
    if not stopped:
        meshes = build_meshes(label_map, table)
        save_mesh_set(meshes, out / "mesh", labels_path)
        clock.lap("mesh")
        for key, item in meshes.meshes.items():
            roundtrip[key] = check_roundtrip(item.display, label_map, item.structure.label, key)
        clock.lap("gate_5")
        tools.append(
            ToolRecord(
                name="vtkSurfaceNets3D",
                version=_vtk_version(),
                role="mesh",
                licence="BSD-3-Clause",
                commercial_use=True,
            )
        )

    # The report: one entry per structure that has voxels.
    study_level = [
        *study.study_gates,
        *stack.gates,
        *orientation,
        *[g for g in anatomy if g.structure is None],
    ]
    everything = [
        *study_level,
        *anatomy,
        *unverified,
        *preview,
        *[g for r in roundtrip.values() for g in r.gates],
    ]
    cut_off = cut_off_structures(anatomy)
    voxel = label_map.voxel_volume_mm3
    structures = []
    for s in present:
        own = [g for g in everything if g.structure == s.key]
        state = structure_state(everything, s.key)
        rt = roundtrip.get(s.key)
        structures.append(
            StructureReport(
                key=s.key,
                label=s.label,
                snomed_code=s.snomed_code,
                clinical_name=s.clinical_name,
                name_en=s.name_en,
                name_es=s.name_es,
                side=s.side,
                tier=best,
                state=state,
                reasons=[
                    g.message for g in [*stopped, *own] if g.outcome in (Outcome.WARN, Outcome.FAIL)
                ],
                volume_mm3=float(np.count_nonzero(label_map.data == s.label) * voxel),
                touches_scan_edge=s.key in cut_off,
                mesh=rt.facts if rt is not None else None,
                gates=own,
            )
        )

    limits = ["small_detail"]
    if (stack.largest_voxel_side_mm or 0) > TIER_A_MAX_VOXEL_MM:
        limits.insert(0, "thick_slices")
    report = FidelityReport(
        pipeline_version=__version__,
        source=[
            SourceSeries(
                role="primary",
                modality=series.modality,
                n_files=series.n_files,
                sha256=series.sha256,
                orientation=stack.orientation,
                sequence=series.sequence,
            )
        ],
        acquisition=Acquisition(
            modality=series.modality,
            shape=image.shape,
            voxel_size_mm=image.spacing,
            slice_axis=stack.slice_axis,
            slice_spacing_mm=stack.slice_spacing_mm,
            slice_thickness_mm=stack.slice_thickness_mm,
            largest_voxel_side_mm=max(image.spacing),
            limits=limits,
        ),
        best_possible_tier=best,
        tools=tools,
        study_gates=study_level,
        structures=structures,
        not_assessed=["disease", "outside_scan", "not_listed", "function"],
    )
    report_path = out / REPORT_NAME
    report.save(report_path)
    write_sidecar(report_path)

    # 6: the model for the browser. Structures that are not reliable are left out.
    glb_path = None
    shown = [s for s in structures if s.state is not State.NOT_RELIABLE]
    if meshes is not None and shown:
        items = [
            GlbStructure(
                meshes.meshes[s.key].structure,
                meshes.meshes[s.key].display,
                s.tier,
                s.state,
                partial=bool(s.touches_scan_edge),
            )
            for s in structures
            if s.key in meshes.meshes
        ]
        glb_path = out / GLB_NAME
        write_glb(
            items,
            glb_path,
            asset_extras={
                "fidelity_report_sha256": sha256_file(report_path),
                "pipeline_version": __version__,
            },
        )
        write_sidecar(glb_path)
    clock.lap("export")

    # 9: text from the report, by templates. A model is never needed, and a failure
    # here never invalidates the model or the report.
    try:
        for audience in ("patient", "clinician"):
            explain(report, audience=audience).save(out / f"explanation-{audience}.json")
    except FactsError as error:
        (out / "explanation-error.txt").write_text(f"{error}\n", encoding="utf-8")
    clock.lap("explain")

    states = {state.value: sum(s.state is state for s in structures) for state in State}
    if stopped:
        reason = "; ".join(f"gate {g.gate} {g.check}: {g.message}" for g in stopped)
        return RunResult("stopped", reason, out, report_path, None, chosen, states, clock.laps)
    return RunResult(
        "complete", choice.reason, out, report_path, glb_path, chosen, states, clock.laps
    )


def _laterality_unverified(
    orientation: list[GateResult], present: list[Structure]
) -> list[GateResult]:
    """A warning for every sided structure when gate 2 found no evidence at all.

    A check that did not run is not a pass. Without anatomical evidence a mirrored
    scan cannot be told from a correct one, so a structure named "left" or "right"
    is not shown as simply consistent with the images.
    """
    if any(g.outcome is not Outcome.NOT_RUN for g in orientation):
        return []
    return [
        GateResult(
            gate=2,
            check="laterality_unverified",
            kind="soft",
            outcome=Outcome.WARN,
            structure=s.key,
            message="Left and right could not be confirmed from the anatomy in this scan.",
        )
        for s in present
        if s.side is not None
    ]


def _best_tier(from_triage: Tier | None, cap: Tier | None, largest_side_mm: float | None) -> Tier:
    tiers = [from_triage or Tier.B, cap or Tier.A]
    if largest_side_mm is None or largest_side_mm > TIER_A_MAX_VOXEL_MM:
        tiers.append(Tier.B)
    return lowest_tier(*tiers)


def _vtk_version() -> str:
    from vtkmodules.vtkCommonCore import vtkVersion

    return vtkVersion.GetVTKVersion()


class _Clock:
    def __init__(self) -> None:
        self.laps: dict[str, float] = {}
        self._last = time.perf_counter()

    def lap(self, name: str) -> None:
        now = time.perf_counter()
        self.laps[name] = round(now - self._last, 2)
        self._last = now


__all__ = ["RunResult", "run_study"]
