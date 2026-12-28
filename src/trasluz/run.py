"""From a study to a verified model: the stages in order, and the fidelity report.

    result = run_study("study-folder/", "out/")

Works with no language model, no Blender and no network. The only step that needs a
GPU is segmentation, and a label map made elsewhere can be given in its place.
"""

from __future__ import annotations

import fcntl
import json
import shutil
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import numpy as np

from . import __version__
from .core import origin
from .core.gates import GATE_NAMES, GateResult, Outcome
from .core.hashing import HashMismatch, sha256_file, sidecar_path, write_sidecar
from .core.making import MAKING_KEY, RUN_NAME, GateMade, Images, Making, Setting, StageMade
from .core.recipe import STANDARD, Reconstruction
from .core.report import (
    Acquisition,
    FidelityReport,
    SourceSeries,
    StructureReport,
    ToolRecord,
)
from .core.structures import State, Structure, StructureTable, Tier, lowest_tier
from .core.volume import load_nifti, save_nifti
from .explain import FactsError, explain, table_problem
from .export import GlbStructure, MeshError, write_glb, write_levels
from .fuse.companions import check_agreement
from .fuse.companions import limits as fuse_limits
from .fuse.own import held_within, model_between, taken_as_is
from .fuse.stage import fuse_study, judge_of
from .ingest import SeriesRecord, StackRecord, ingest_study, tolerances
from .ingest.errors import IngestError
from .mesh import DisplayParameters, build_levels, build_meshes, save_mesh_set
from .mesh.threads import worker_count
from .prepare import (
    MIN_RATIO,
    Interpolated,
    InterpolationRecord,
    can_refine,
    check_measured_slices,
    choice_settings,
    interpolate_files,
    left_as_drawn,
    needs_filling,
    refine_files,
)
from .triage import TriageRecord, rejection, triage
from .triage import limits as triage_limits
from .verify import anatomy as anatomy_gate
from .verify import orientation as orientation_gate
from .verify.anatomy import (
    check_anatomy,
    cut_off_structures,
    structure_state,
    study_warnings_by_structure,
)
from .verify.image_edges import check_image_edges
from .verify.image_edges import limits as edge_limits
from .verify.orientation import check_orientation, heart_confirms_sides
from .verify.roundtrip import RoundTripLimits, check_roundtrips

Status = Literal["complete", "stopped", "refused", "error"]

#: The segmentation task used when none is named.
DEFAULT_TASK = {"CT": "total", "MR": "total_mr"}

#: Above this largest voxel side a structure cannot be tier A (docs/accuracy-and-verification.md).
TIER_A_MAX_VOXEL_MM = 1.25
#: Thick slices are filled in until they are at most this far apart (experiments/thick-slice).
FILL_TO_MM = 1.0

REPORT_NAME = "fidelity-report.json"
GLB_NAME = "model.glb"
#: Every file by which a reader finds the result of a run, by its place in the run folder.
RESULTS = (
    RUN_NAME,
    REPORT_NAME,
    GLB_NAME,
    "explanation-patient.json",
    "explanation-clinician.json",
    "explanation-error.txt",
    "ingest/study.json",
    "segment/labels.nii.gz",
    "segment/structures.json",
    "mesh/meshes.json",
)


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
    making: Making | None = None
    """How the run was made (docs/runs.md)."""

    @property
    def exit_code(self) -> int:
        return {"complete": 0, "stopped": 2, "refused": 3, "error": 1}[self.status]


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
    earlier_runs: Sequence[str | Path] = (),
    reconstruction: Reconstruction = STANDARD,
) -> RunResult:
    """Run every stage on ``source`` (a folder, a ZIP or a NIfTI file).

    ``labels_path`` and ``table_path`` supply a label map on the grid of the chosen
    stack, and its structure table, instead of running a segmentation model. A hard
    gate that fails stops the run: nothing is corrected automatically.

    ``earlier_runs``: run folders of the same study. What they segmented of the other series is
    used again when nothing that shapes it has changed.

    However the run ends, ``run.json`` in the output folder says how: complete, stopped
    or refused, with the reason, the stack that was chosen and how the run was made.
    """
    out = Path(out_dir)
    notes = _Notes()
    out.mkdir(parents=True, exist_ok=True)
    with _only_run_in(out):
        # What an earlier run left here must not be taken for the result of this one.
        given = {Path(p).resolve() for p in (source, labels_path, table_path) if p is not None}
        for name in RESULTS:
            if (out / name).resolve() in given:
                continue  # an earlier result handed in as the input of this run
            for stale in (out / name, sidecar_path(out / name)):
                stale.unlink(missing_ok=True)
        try:
            result = _run_study(
                source,
                out,
                notes,
                task=task,
                labels_path=labels_path,
                table_path=table_path,
                stack_id=stack_id,
                second_reader=second_reader,
                allow_preview=allow_preview,
                earlier_runs=[Path(p) for p in earlier_runs],
                reconstruction=reconstruction,
            )
        except BaseException as error:
            # The reason is the kind of error only: its text may quote a path or a header value.
            _write_status(RunResult("error", type(error).__name__, out, making=notes.making()))
            raise
        result.making = notes.making()
        _write_status(result)
    return result


class RunFolderBusy(RuntimeError):
    """Another run is writing to this output folder."""


@contextmanager
def _only_run_in(out: Path) -> Iterator[None]:
    """Hold the folder for one run. The lock goes when the process ends, however it ends."""
    with open(out / ".run.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RunFolderBusy(f"another run is writing to {out.name}") from error
        yield


def _longer_fill_not_accepted(record, meshes, roundtrip) -> set[int]:
    """Labels that were filled further than usual between slices and then failed gate 5."""
    if record is None:
        return set()
    longer = {
        f.label
        for f in record.structures
        if f.other_series
        or f.model_between
        or (f.hold_out is not None and f.hold_out.result == "other_reach_predicts_better")
    }
    return {
        m.structure.label
        for key, m in meshes.meshes.items()
        if m.structure.label in longer and not roundtrip[key].passed
    }


def _checked_levels(levels, meshes, label_map, model_mm, roundtrip, limits):
    """Gate 5 on every level. Returns the levels that may be served, their measured errors,
    and per structure the levels at which it kept finer triangles.

    The finest level is the full display meshes, which ``roundtrip`` already measured, so
    it is not measured twice. A coarser level must not show a structure that fails gate 5
    when its full mesh passed: such a structure keeps the triangles of the next finer
    level, which did pass, and the error measured there.
    """
    served, errors, kept = [], {}, {}
    for level in levels:
        if not served and all(
            m.mesh is meshes.meshes[k].display for k, m in level.meshes.items()
        ):
            checks = roundtrip
        else:
            checks = check_roundtrips(
                {k: (m.mesh, meshes.meshes[k].structure.label) for k, m in level.meshes.items()},
                label_map,
                limits=limits,
                model_resolution_mm=model_mm,
            )
        measured = {
            k: MeshError(
                mean_mm=c.deviation.mean_mm,
                p95_mm=c.deviation.p95_mm,
                max_mm=c.deviation.max_mm,
            )
            for k, c in checks.items()
        }
        failed = [k for k, c in checks.items() if roundtrip[k].passed and not c.passed]
        if failed:
            if not served:
                raise ValueError(f"level {level.name} failed gate 5 after passing it")
            finer = served[-1]
            level = replace(level, meshes={**level.meshes, **{k: finer.meshes[k] for k in failed}})
            measured.update({k: errors[finer.name][k] for k in failed})
            for k in failed:
                kept.setdefault(k, []).append(level.name)
        served.append(level)
        errors[level.name] = measured
    return served, errors, kept


def _write_status(result: RunResult) -> None:
    def name(path: Path | None) -> str | None:
        return path.relative_to(result.out_dir).as_posix() if path is not None else None

    record = {
        "tool": "trasluz",
        "version": __version__,
        "status": result.status,
        "reason": result.reason,
        "stack_id": result.stack_id,
        "report": name(result.report_path),
        "model": name(result.glb_path),
        "states": result.states,
        "seconds": result.seconds,
        MAKING_KEY: result.making and result.making.model_dump(mode="json"),
    }
    path = result.out_dir / RUN_NAME
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_sidecar(path)


def _run_study(
    source: str | Path,
    out: Path,
    notes: _Notes,
    *,
    task: str | None,
    labels_path: str | Path | None,
    table_path: str | Path | None,
    stack_id: str | None,
    second_reader: bool,
    allow_preview: bool,
    earlier_runs: Sequence[Path],
    reconstruction: Reconstruction,
) -> RunResult:
    clock = notes.clock

    # 1 and 2: read the study, check its geometry, choose what to build from.
    notes.stage("ingest", second_reader=second_reader, planned_passes=list(reconstruction.passes))
    notes.limits[1] = tolerances.limits()
    try:
        study = ingest_study(source, out / "ingest", second_reader=second_reader)
    except IngestError as error:
        # Nothing usable was found. That is a refusal with a reason, not a crash.
        return RunResult("refused", str(error), out, seconds=clock.laps)
    choice = triage(study)
    clock.lap("ingest")
    chosen = stack_id or choice.primary
    notes.gates = list(study.study_gates)
    notes.stage("triage", stack=None, reason=choice.reason, **triage_limits())
    if chosen is None or not choice.candidates:
        return RunResult("refused", choice.reason, out, seconds=clock.laps)
    if chosen not in {c.stack_id for c in choice.candidates}:
        return RunResult("refused", "this study has no stack with that name", out, seconds=clock.laps)
    series, stack = study.stack(chosen)
    notes.images = images_of(series, stack)
    notes.gates += stack.gates
    notes.stage("triage", **_choice(choice, chosen), **triage_limits())
    if series.localizer or series.reformat:
        # They have no depth of their own, so naming one by hand changes nothing.
        reason = rejection(series, stack) or choice.reason
        return RunResult("refused", reason, out, stack_id=chosen, seconds=clock.laps)
    if not stack.usable or stack.volume_file is None:
        failed = [g.message for g in stack.gates if g.stops_pipeline]
        reason = "; ".join(failed) or "the chosen stack is not usable"
        return RunResult("refused", reason, out, stack_id=chosen, seconds=clock.laps)

    volume_path = out / "ingest" / stack.volume_file
    if stack.volume_sha256 and sha256_file(volume_path) != stack.volume_sha256:
        raise HashMismatch(f"{volume_path} changed after it was written")
    image = load_nifti(volume_path)
    candidate = choice.candidate(chosen)
    by_hand = _chosen_by_hand(choice, chosen)
    best = _best_tier(candidate.best_tier, stack.tier_cap, stack.largest_voxel_side_mm)

    # 4: segmentation, or a label map made elsewhere.
    tools = [ToolRecord(name=n, version=v, role="reader") for n, v in sorted(study.readers.items())]
    preview: list[GateResult] = []
    model_mm, said = None, None  # not known for a label map made elsewhere
    if labels_path is not None:
        if table_path is None:
            raise ValueError("a label map needs its structure table")
        table = StructureTable.load(table_path)
        if problem := table_problem(table):
            return RunResult("refused", problem, out, stack_id=chosen, seconds=clock.laps)
        label_map = load_nifti(labels_path)
        # Kept in the run folder, like a model's result, so that a viewer can show the labels.
        kept = out / "segment"
        kept.mkdir(parents=True, exist_ok=True)
        if Path(labels_path).resolve() != (kept / "labels.nii.gz").resolve():
            # Written anew, not copied: a NIfTI header can hold free text from its source.
            save_nifti(label_map, kept / "labels.nii.gz")
        if Path(table_path).resolve() != (kept / "structures.json").resolve():
            shutil.copyfile(table_path, kept / "structures.json")
        notes.stage(
            "segment",
            labels_from="a label map supplied by the caller",
            labels_sha256=write_sidecar(kept / "labels.nii.gz"),
            table_sha256=write_sidecar(kept / "structures.json"),
            made_by=sorted({s.model for s in table.structures if not set(s.model) & set("/\\")}),
        )
        labels_path = kept / "labels.nii.gz"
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
        notes.stage("segment", labels_from="model", task=name, allow_preview=allow_preview)
        done = segment(volume_path, out / "segment", name, allow_preview=allow_preview)
        label_map, table = done.label_map, done.table
        said = done.provenance
        notes.stage(
            "segment",
            done.models_by_structure(),
            labels_from="model",
            allow_preview=allow_preview,
            model=done.tool.name,
            version=done.tool.version,
            weights_sha256=done.tool.checksum,
            device=said.get("device"),
            cuda=(said.get("versions") or {}).get("cuda"),
            steps_tried=[a["step"] for a in said.get("attempts", [])],
            **_spine_model(said.get("spine_model")),
            **({"task": name} | done.tool.parameters),
        )
        if said.get("device") == "gpu":
            notes.gpu = said.get("gpu")
        if problem := table_problem(table):  # a class without a reviewed name keeps its own
            return RunResult("refused", problem, out, stack_id=chosen, seconds=clock.laps)
        labels_path = done.label_map_path
        preview = done.preview_gates()
        model_mm = done.provenance.get("model_resolution_mm")
        tools += [done.tool, *done.more_tools]
    clock.lap("segment")
    if not label_map.same_grid(image):
        raise ValueError("the label map is not on the grid of the image")

    # 4a: outlines at the resolution of the image. What the model gave is kept beside them.
    # From here on the labels have the scan's own resolution, and gate 5 is held to it.
    edges: list[GateResult] = []
    agreement: list[GateResult] = []
    outline_path, judge = None, None
    if "refine" in reconstruction.passes and can_refine(image, model_mm):
        step_mm, given_map = model_mm, label_map
        kept = out / "segment" / "labels-model.nii.gz"
        shutil.copyfile(labels_path, kept)
        write_sidecar(kept)
        unmoved = left_as_drawn(table)
        refined = refine_files(volume_path, labels_path, out / "refine", model_mm, keep=unmoved)
        shutil.copyfile(out / "refine" / "labels.nii.gz", labels_path)
        write_sidecar(labels_path)
        label_map = load_nifti(labels_path)
        outline_path = out / "refine" / "outline.nii.gz"
        judge = judge_of(study, choice, chosen, label_map, out / "ingest")
        edges = check_image_edges(
            image, given_map, label_map, load_nifti(outline_path), table, step_mm, judge, unmoved
        )
        model_mm = None
        clock.lap("refine")
        notes.stage(
            "refine",
            {
                table.by_label(s.label).key: s.model_dump(mode="json", exclude={"label"})
                for s in refined.structures
            },
            model_resolution_mm=refined.model_resolution_mm,
            judged_by_second_series=judge is not None,
            **refined.parameters,
        )

    # Gates 2 and 3.
    orientation = check_orientation(label_map, table, image)
    anatomy = check_anatomy(label_map, table, image, series.modality)
    present = [s for s in table.structures if np.any(label_map.data == s.label)]
    unverified, sides_limit = _laterality_unverified(orientation, present, stack.straight_from_scanner)
    clock.lap("gates_2_3")
    notes.stage("gates_2_3")
    notes.limits |= {2: orientation_gate.limits(), 3: anatomy_gate.limits()}
    notes.gates += [*orientation, *anatomy, *unverified, *preview]
    stopped = [g for g in [*study.study_gates, *stack.gates, *orientation] if g.stops_pipeline]

    # 4b: fill in between thick slices, for the surfaces only. The gates above, the volumes and
    # the slice views keep the labels on the grid of the scan.
    # 5: meshes and gate 5, both on the map the surfaces are made from. Skipped when a hard
    # gate has already stopped the study.
    # A structure whose own slices chose a longer fill between them keeps it only if its surface
    # passes gate 5. If it does not, 4b and 5 are done once more with the usual fill for it.
    shape_map = label_map
    round_trip_limits = RoundTripLimits()
    filled: list[GateResult] = []
    meshes = None
    roundtrip: dict[str, object] = {}
    fill_needed = not stopped and needs_filling(label_map, TIER_A_MAX_VOXEL_MM)
    not_accepted: set[int] = set()
    shutil.rmtree(out / "prepare", ignore_errors=True)  # an earlier run may have left one
    views, own_view, own_labels = [], None, []
    if fill_needed and outline_path is not None and "fusion" in reconstruction.passes:
        views, fused = fuse_study(
            study,
            choice,
            chosen,
            label_map,
            out,
            task=name,
            spacing_mm=FILL_TO_MM,
            model_mm=step_mm,
            allow_preview=allow_preview,
            made=said,
            earlier_runs=earlier_runs,
        )
        if fused is not None:
            agreement = check_agreement(fused, table)
            clock.lap("fuse")
            notes.stage(
                "fuse",
                stacks=[s.stack_id for s in fused.series],
                used=[s.stack_id for s in fused.series if s.used],
                **fuse_limits(),
            )
    if fill_needed and outline_path is not None and "prediction" in reconstruction.passes:
        own_view, own_labels = model_between(out / "segment", said, label_map, table, FILL_TO_MM)
    for _ in range(2):
        record = None
        if fill_needed:
            record = interpolate_files(
                labels_path,
                out / "prepare",
                target_spacing_mm=FILL_TO_MM,
                usual_reach_for=sorted(not_accepted),
                outline_path=outline_path,
                others=views,
                model_view=own_view,
                model_view_for=own_labels,
                model_view_as_is_for=taken_as_is(own_labels, table),
                model_view_holds=held_within(own_labels, table),
            )
            shape_map = load_nifti(out / "prepare" / "labels.nii.gz")
            filled = [check_measured_slices(label_map, Interpolated(shape_map, record))]
            best = lowest_tier(best, Tier.B)
            clock.lap("prepare")
            notes.stage("prepare", _reaches(record, table), **_filling(record))
            if any(g.stops_pipeline for g in filled):
                break
        if stopped:
            break
        if record is None:
            notes.stage("prepare", **_filling(None))
        meshes = build_meshes(
            label_map,
            table,
            DisplayParameters(
                model_resolution_mm=model_mm,
                iterations=reconstruction.iterations,
                outline_iterations=reconstruction.outline_iterations,
            ),
            filled=shape_map if shape_map is not label_map else None,
            outline=None
            if outline_path is None
            else load_nifti(out / "prepare" / "outline.nii.gz" if fill_needed else outline_path),
        )
        save_mesh_set(meshes, out / "mesh", labels_path)
        clock.lap("mesh")
        notes.stage(
            "mesh",
            {k: {"filled_between_slices": m.filled} for k, m in meshes.meshes.items()}
            if record is not None
            else None,
            method="vtkSurfaceNets3D, bounded smoothing",
            **asdict(meshes.display_parameters),
            bound_mm=meshes.display_bound_mm,
        )
        roundtrip = check_roundtrips(
            {key: (m.display, m.structure.label) for key, m in meshes.meshes.items()},
            label_map,
            limits=round_trip_limits,
            model_resolution_mm=model_mm,
        )
        clock.lap("gate_5")
        notes.stage("gate_5", model_resolution_mm=model_mm)
        notes.limits[5] = asdict(round_trip_limits) | (edge_limits() if edges else {})
        again = _longer_fill_not_accepted(record, meshes, roundtrip) - not_accepted
        if not again:
            break
        not_accepted |= again
    if any(g.stops_pipeline for g in filled):
        stopped += [g for g in filled if g.stops_pipeline]
        meshes, roundtrip = None, {}
    if meshes is not None:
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
        *filled,
        *by_hand,
        *[g for g in anatomy if g.structure is None],
        *_checks_not_run(meshes is not None),
    ]
    everything = [
        *study_level,
        *study_warnings_by_structure(study_level, present),
        *anatomy,
        *unverified,
        *preview,
        *edges,
        *agreement,
        *[g for r in roundtrip.values() for g in r.gates],
    ]
    notes.gates = everything
    cut_off = cut_off_structures(anatomy)
    # Without a confirmed scale a volume would be a number nobody can stand behind.
    voxel = label_map.voxel_volume_mm3 if candidate.to_scale else None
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
                volume_mm3=None
                if voxel is None
                else float(np.count_nonzero(label_map.data == s.label) * voxel),
                touches_scan_edge=s.key in cut_off,
                mesh=rt.facts if rt is not None else None,
                gates=own,
            )
        )

    limits = ["small_detail"]
    if (stack.largest_voxel_side_mm or 0) > TIER_A_MAX_VOXEL_MM:
        limits.insert(0, "thick_slices")
    if series.source == "nifti":
        limits.append("acquisition_not_stated")
    if not candidate.to_scale:
        limits.append("scale_unconfirmed")
    if by_hand:
        limits.append("chosen_by_hand")
    if sides_limit:
        limits.append(sides_limit)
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
                mesh_facts={
                    "between_slices": (
                        "filled in" if meshes.meshes[s.key].filled else "measured slices only"
                    )
                },
            )
            for s in structures
            if s.key in meshes.meshes
        ]
        # The study's limits travel with every export (decision 24): a model file opened
        # elsewhere must still say, for example, where its left and right come from.
        extras = {
            "fidelity_report_sha256": sha256_file(report_path),
            "pipeline_version": __version__,
            "limits": list(limits),
            "best_possible_tier": best.value,
        }
        shutil.rmtree(out / "levels", ignore_errors=True)  # an earlier run may have left some
        levels, errors, finer = _checked_levels(
            build_levels(meshes), meshes, label_map, model_mm, roundtrip, round_trip_limits
        )
        write_levels(
            levels,
            items,
            out / "levels",
            errors=errors,
            smoothing_bound_mm=meshes.display_bound_mm,
            model_resolution_mm=model_mm,
            asset_extras=extras,
        )
        clock.lap("levels")
        notes.stage(
            "levels",
            {k: {"finer_triangles_kept_at": names} for k, names in finer.items()},
            names=[level.name for level in levels],
            bounds_mm=[level.bound_mm for level in levels],
        )
        glb_path = out / GLB_NAME
        write_glb(
            items,
            glb_path,
            asset_extras=extras,
        )
        write_sidecar(glb_path)
    clock.lap("export")
    notes.stage("export")

    # 9: text from the report, by templates. A model is never needed, and a failure
    # here never invalidates the model or the report.
    try:
        for audience in ("patient", "clinician"):
            explain(report, audience=audience).save(out / f"explanation-{audience}.json")
    except FactsError as error:
        (out / "explanation-error.txt").write_text(f"{error}\n", encoding="utf-8")
    clock.lap("explain")
    notes.stage("explain", written_by="templates")

    states = {state.value: sum(s.state is state for s in structures) for state in State}
    if stopped:
        reason = "; ".join(f"gate {g.gate} {g.check}: {g.message}" for g in stopped)
        return RunResult("stopped", reason, out, report_path, None, chosen, states, clock.laps)
    reason = by_hand[0].message if by_hand else choice.reason
    return RunResult(
        "complete", reason, out, report_path, glb_path, chosen, states, clock.laps
    )


def _laterality_unverified(
    orientation: list[GateResult], present: list[Structure], from_scanner: bool
) -> tuple[list[GateResult], str | None]:
    """What to say unless the shape of a whole heart confirmed left and right.

    Only the shape of a whole heart exposes one (measured: see verify/orientation.py).
    Without it, left and right rest on the orientation the scanner recorded. For original
    DICOM images that record is the scanner's own, and the report states the limit once.
    For anything else (NIfTI, derived images, screenshots) there is no such record to lean
    on, so every sided structure also asks for care. A check that did not run is never a
    pass. See decision 24.
    """
    if heart_confirms_sides(orientation):
        return [], None
    if from_scanner:
        return [], "sides_from_scanner_record"
    warnings = [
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
    return warnings, "sides_unconfirmed"


def _chosen_by_hand(choice: TriageRecord, chosen: str) -> list[GateResult]:
    """A warning about the whole study when a person named another stack than the rules chose."""
    if chosen == choice.primary:
        return []
    candidate = choice.candidate(chosen)
    message = "These images were chosen by hand; the program's rules chose others."
    if candidate.role == "rejected":
        message = f"These images were chosen by hand; the program's rules had left them out: {candidate.reason}"
    return [
        GateResult(
            gate=1,
            check="chosen_by_hand",
            kind="soft",
            outcome=Outcome.WARN,
            message=message,
            values={"chosen": chosen, "chosen_by_rules": choice.primary},
        )
    ]


def _checks_not_run(meshes_built: bool) -> list[GateResult]:
    """The gates this run did not go through, said out loud: a missing one looks like a pass."""
    missing: list[tuple[int, str, Literal["hard", "soft"], str]] = [
        (4, "second_model", "soft", "No independent second model was run, so nothing was compared."),
        (6, "geometry_lock", "hard", "No scene was built from this model, so there was nothing to compare."),
        (7, "contour_overlay", "hard", "Nobody has reviewed the outlines on the source images yet."),
    ]
    if not meshes_built:
        missing.insert(1, (5, "mesh_round_trip", "hard", "No surface was built, so there was none to check."))
    return [
        GateResult(gate=n, check=check, kind=kind, outcome=Outcome.NOT_RUN, message=message)
        for n, check, kind, message in missing
    ]


def _best_tier(from_triage: Tier | None, cap: Tier | None, largest_side_mm: float | None) -> Tier:
    tiers = [from_triage or Tier.B, cap or Tier.A]
    if largest_side_mm is None or largest_side_mm > TIER_A_MAX_VOXEL_MM:
        tiers.append(Tier.B)
    return lowest_tier(*tiers)


def _vtk_version() -> str:
    from vtkmodules.vtkCommonCore import vtkVersion

    return vtkVersion.GetVTKVersion()


class _Notes:
    """Collects how the run is made, so that the record exists however the run ends."""

    def __init__(self) -> None:
        self.clock = _Clock()
        self.images: Images | None = None
        self.gates: list[GateResult] = []
        self.limits: dict[int, dict[str, Setting]] = {}
        self.gpu: dict | None = None
        self._stages: dict[str, StageMade] = {}
        self._started = datetime.now(UTC)
        self._program = origin.program()

    def stage(
        self, name: str, structures: dict[str, dict[str, Setting]] | None = None, /, **settings: Setting
    ) -> None:
        """A stage that is noted again, because it ran again or now knows more, replaces itself."""
        self._stages[name] = StageMade(name=name, settings=settings, structures=structures or {})

    def making(self) -> Making:
        laps = self.clock.laps
        return Making(
            started_at=self._started,
            program=self._program,
            images=self.images,
            stages=[
                s.model_copy(update={"seconds": laps.get(s.name)}) for s in self._stages.values()
            ],
            gates=[self._gate(n) for n in GATE_NAMES],
            machine=origin.machine(threads=worker_count(), gpu=self.gpu),
        ).sealed()

    def _gate(self, n: int) -> GateMade:
        own = [g for g in self.gates if g.gate == n]
        ran = {g.check for g in own if g.outcome is not Outcome.NOT_RUN}
        return GateMade(
            gate=n,
            name=GATE_NAMES[n],
            ran=bool(ran),
            checks=sorted(ran),
            checks_not_run=sorted({g.check for g in own} - ran),
            limits=self.limits.get(n, {}) if ran else {},
        )


def images_of(series: SeriesRecord, stack: StackRecord) -> Images:
    return Images(
        modality=series.modality,
        series_sha256=series.sha256,
        volume_sha256=stack.volume_sha256,
        shape=stack.shape,
        voxel_size_mm=stack.voxel_size_mm,
        affine_lps=stack.affine_lps,
    )


def _choice(choice: TriageRecord, chosen: str) -> dict[str, Setting]:
    """Which stack, who chose it and why."""
    c = choice.candidate(chosen)
    return {
        "stack": chosen,
        "chosen_by": "rules" if chosen == choice.primary else "hand",
        "chosen_by_rules": choice.primary,
        "reason": c.reason,
        "score": c.score,
        **{f"points_{name}": value for name, value in c.points.items()},
    }


def _spine_model(said: dict | None) -> dict[str, Setting]:
    """What the model for single vertebrae did. Empty where the task has none."""
    if not said:
        return {}
    return {
        "spine_model": said.get("model") if said.get("used") else None,
        "spine_weights_sha256": said.get("weights_sha256") if said.get("used") else None,
        "spine_model_not_used": sorted(said.get("not_used") or {}),
    }


def _filling(record: InterpolationRecord | None) -> dict[str, Setting]:
    asked = {"fill_above_mm": TIER_A_MAX_VOXEL_MM, "fill_above_pixel_ratio": MIN_RATIO}
    if record is None:
        return {"filled": False, **asked}
    return {
        "filled": True,
        **asked,
        "fill_to_mm": FILL_TO_MM,
        "method": record.method,
        "slice_interval_mm": record.slice_interval_mm,
        "output_interval_mm": record.output_interval_mm,
        "output_slices_per_slice": record.subdivisions,
        **choice_settings(),
    }


#: What the hold-out test said, as a fact of the run. That another reach predicted the hidden slices
#: better is no statement about the model (``prepare.records.HoldOut``).
_TEST_SAYS = {
    "other_reach_predicts_better": "other_reach_chosen",
    "other_reach_not_accepted": "other_reach_taken_back_by_gate_5",
    "usual_reach_kept": "usual_reach_kept",
    "too_few_slices": "too_few_slices",
}


def _reaches(record: InterpolationRecord, table: StructureTable) -> dict[str, dict[str, Setting]]:
    """How far each structure was filled between slices, and how that was chosen."""
    return {
        table.by_label(f.label).key: {
            "reach_intervals": f.reach_intervals,
            "test": _TEST_SAYS[f.hold_out.result] if f.hold_out else None,
            "shape_between": "other series"
            if f.other_series
            else "the segmentation model's own finer map, not measured"
            + (", as it is" if f.model_as_is else "")
            if f.model_between
            else "the slices alone",
        }
        for f in record.structures
    }


class _Clock:
    def __init__(self) -> None:
        self.laps: dict[str, float] = {}
        self._last = time.perf_counter()

    def lap(self, name: str) -> None:
        now = time.perf_counter()
        # A stage that runs twice (see the second pass of 4b and 5) counts with both times.
        self.laps[name] = round(self.laps.get(name, 0.0) + now - self._last, 2)
        self._last = now


__all__ = ["RunResult", "images_of", "run_study"]
