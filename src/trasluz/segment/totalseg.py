"""Runs TotalSegmentator as a subprocess and turns its output into the stage's artefacts.

One job at a time (the ``gpu-run`` lock), usage statistics off, open tasks only, and no
network: weights are fetched beforehand with :func:`download_weights`.

When memory runs out the next step of the plan is tried, in the order of
docs/architecture.md: split at full quality, a region subset, the CPU, and last the
low-resolution model, whose result is marked as a preview.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import nibabel as nib
import numpy as np

from trasluz import __version__
from trasluz.core.gates import GateResult, Outcome
from trasluz.core.hashing import sha256_bytes, sha256_file, write_sidecar
from trasluz.core.report import ToolRecord
from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume, load_nifti, save_nifti

from . import spine as spine_model
from .handover import HandedOver, hand_over
from .settings import SegmentationError, Settings, require_usage_stats_off
from .table import (
    build_table,
    excluded_classes,
    merged_classes,
    names_review_status,
    unnamed_classes,
)

OPEN_TASKS = ("total", "total_mr")
#: Open as well, but no task to choose: the levels of the spine, added to ``total_mr``.
HELPER_TASKS = ("vertebrae_mr",)
LICENCE = "Apache-2.0 (code); weights of the open tasks need no licence key"

#: GPU memory a job needs: a fixed part and a part per million voxels of the resampled image.
#: Measured on the lab's RTX 3060 Ti with TotalSegmentator 2.18.0, above what the card already
#: held: 6458 MB (``total``, 32.4 Mvoxel), 6448 MB (``total``, 32.2), 2092 MB (``total_mr``, 2.0),
#: and 3402 MB for the first one split. Other cards and larger images may differ.
VRAM_FIXED_MB = 1900
VRAM_PER_MVOXEL_MB = 141
VRAM_RESERVE = 1.05
#: The size of the region is not known beforehand.
VRAM_REGION_MB = 3500

#: TotalSegmentator splits by itself only above this many slices along the body axis;
#: with fewer, the three overlapping parts are too short to be useful.
MIN_SPLIT_SLICES = 200

#: Labels of the spine model on its own 1 mm grid, next to ``labels.nii.gz``.
SPINE_FILE = "spine-1mm.nii.gz"

STEP_ORDER = ("default", "split", "roi_subset", "cpu", "fast")

_HERE = Path(__file__).parent
_INSUFFICIENT_VRAM = 75
_OUT_OF_MEMORY = re.compile(
    r"out of memory|OutOfMemoryError|MemoryError|Unable to allocate"
    r"|background worker|Cannot allocate memory",
    re.IGNORECASE,
)


class LicenceRequired(SegmentationError):
    """The task needs a TotalSegmentator licence key. This project does not use such tasks."""


class WeightsMissing(SegmentationError):
    """Weights are not installed. A segmentation job never downloads anything."""


class GridMismatch(SegmentationError):
    """The label map did not come back on the grid of the input image."""


@dataclass(frozen=True)
class Step:
    name: str
    arguments: tuple[str, ...]
    weights: tuple[str, ...]
    min_free_mb: int = 0
    preview: bool = False


@dataclass
class SegmentationResult:
    label_map: Volume
    table: StructureTable
    tool: ToolRecord
    provenance: dict
    label_map_path: Path
    table_path: Path
    provenance_path: Path
    preview: bool
    not_found: list[str] = field(default_factory=list)
    """Classes the model was asked for and did not label. Not evidence of absence."""
    more_tools: list[ToolRecord] = field(default_factory=list)
    """Records of the other models that gave structures of this result, next to ``tool``."""

    def models_by_structure(self) -> dict[str, dict[str, str]]:
        """Which model gave which structure, in the form that the record of a run takes."""
        return {s.key: {"model": s.model} for s in self.table.structures}

    def preview_gates(self) -> list[GateResult]:
        """One warning per structure when the low-resolution model produced the result."""
        if not self.preview:
            return []
        mm = self.provenance["model_resolution_mm"]
        return [
            GateResult(
                gate=3,
                check="segmentation_preview",
                kind="soft",
                outcome=Outcome.WARN,
                structure=s.key,
                message=f"Preview: made with the low-resolution model ({mm} mm).",
                values={"model_resolution_mm": mm},
            )
            for s in self.table.structures
            if not (self.more_tools and s.label > spine_model.OFFSET)  # made by the other model
        ]


# -- what is installed ----------------------------------------------------


def introspect(settings: Settings, task: str) -> dict:
    """Versions, classes, codes and weight folders, as the installed package reports them."""
    # The package creates its configuration file on some imports, so check first.
    require_usage_stats_off(settings.totalseg_home)
    run = subprocess.run(
        [str(settings.seg_python), "-I", str(_HERE / "_introspect.py"), task],
        capture_output=True,
        text=True,
        timeout=300,
        env=_child_env(settings),
        check=False,
    )
    if run.returncode != 0:
        raise SegmentationError(f"cannot query TotalSegmentator: {run.stderr.strip()[-500:]}")
    info = json.loads(run.stdout.strip().splitlines()[-1])
    info["classes"] = {int(k): v for k, v in info["classes"].items()}
    return info


def _child_env(settings: Settings, tmp: Path | None = None) -> dict[str, str]:
    env = dict(os.environ, TOTALSEG_HOME_DIR=str(settings.totalseg_home))
    if tmp is not None:
        env["TMPDIR"] = str(tmp)  # /tmp may be held in RAM
    return env


def _installed(info: dict, folders: Sequence[str]) -> bool:
    """True when every folder holds a trained model. An interrupted download leaves none."""
    root = Path(info["weights_dir"])
    return all(any((root / f).rglob("checkpoint_final.pth")) for f in folders)


def download_weights(settings: Settings, task: str, timeout_s: float = 6 * 3600) -> None:
    """Fetch the weights of an open task. Needs the network; no patient data is involved."""
    _require_open(task)
    require_usage_stats_off(settings.totalseg_home)
    tool = settings.totalseg_bin.with_name("totalseg_download_weights")
    subprocess.run([str(tool), "-t", task], check=True, timeout=timeout_s, env=_child_env(settings))
    require_usage_stats_off(settings.totalseg_home)


def _require_open(task: str) -> None:
    if task not in OPEN_TASKS + HELPER_TASKS:
        raise LicenceRequired(f"task {task!r} is not one of the open tasks {OPEN_TASKS}")


# -- the plan -------------------------------------------------------------


@dataclass(frozen=True)
class ModelGrid:
    """Size of the image once resampled to the resolution of the model."""

    mvoxels: float
    body_slices: int  # along the axis TotalSegmentator splits

    @classmethod
    def of(cls, volume_path: Path, model_mm: float) -> ModelGrid:
        img = nib.load(str(volume_path))
        axis = int(np.where(nib.orientations.io_orientation(img.affine)[:, 0] == 2)[0][0])
        size = np.array(img.shape[:3]) * np.linalg.norm(img.affine[:3, :3], axis=0) / model_mm
        return cls(float(np.prod(size)) / 1e6, math.floor(size[axis]))

    def vram_mb(self, share: float = 1.0) -> int:
        """Free memory to ask for when ``share`` of the image is processed at once."""
        return round((VRAM_FIXED_MB + VRAM_PER_MVOXEL_MB * self.mvoxels * share) * VRAM_RESERVE)


def plan_steps(
    info: dict,
    grid: ModelGrid,
    only: Sequence[str] | None = None,
    fallback_subset: Sequence[str] | None = None,
) -> tuple[list[Step], list[str]]:
    """The steps to try, in order, and why any step was left out."""
    w = info["weights"]
    notes: list[str] = []

    def weights_for(subset: Sequence[str] | None) -> tuple[str, ...]:
        if not subset:
            return tuple(p["folder"] for p in w["full"])
        parts = [p["folder"] for p in w["full"] if set(p["classes"]) & set(subset)]
        return (*parts, *([w["region"]] if w["region"] else []))

    want = ("--roi_subset", *only) if only else ()
    full = weights_for(only)
    steps = [Step("default", want, full, VRAM_REGION_MB if only else grid.vram_mb())]

    if only:
        notes.append("split: left out, the image is already cropped to the requested classes")
    elif grid.body_slices < MIN_SPLIT_SLICES:
        notes.append(f"split: left out, only {grid.body_slices} slices along the body axis")
    else:
        arguments, folders = ("--force_split",), full
        if w["body"] and _installed(info, [w["body"]]):
            arguments, folders = ("--force_split", "--body_seg"), (*full, w["body"])
        # Each part is a third of the image plus an overlap of 20 slices on both sides.
        share = 1 / 3 + 40 / grid.body_slices
        steps.append(Step("split", arguments, folders, grid.vram_mb(share)))

    if fallback_subset:
        arguments = ("--roi_subset", *fallback_subset)
        steps.append(Step("roi_subset", arguments, weights_for(fallback_subset), VRAM_REGION_MB))
    else:
        notes.append("roi_subset: left out, the caller named no smaller region")

    steps.append(Step("cpu", ("--device", "cpu", *want), full))

    if w["fast"] and _installed(info, [w["fast"]]):
        share = (w["full_mm"] / w["fast_mm"]) ** 3
        steps.append(Step("fast", ("--fast", *want), (w["fast"],), grid.vram_mb(share), preview=True))
    else:
        notes.append("fast: left out, its weights are not installed")
    return steps, notes


# -- one attempt ----------------------------------------------------------


@dataclass
class _Attempt:
    record: dict
    log: str

    @property
    def ok(self) -> bool:
        return self.record["returncode"] == 0

    @property
    def out_of_memory(self) -> bool:
        code = self.record["returncode"]
        # 137 and -9: the kernel killed the job, which on this host means system memory.
        return code in (_INSUFFICIENT_VRAM, 137, -9) or bool(_OUT_OF_MEMORY.search(self.log))


def _run_to_the_end(command: list[str], env: dict[str, str], grace_s: float = 10.0) -> str:
    """Runs the job and returns what it wrote to stderr.

    If this process is interrupted meanwhile (Ctrl+C, or a stop request the caller turned
    into an exception), the job is asked to end first, so that the monitor can end the
    model's own processes; it is killed only if it does not. The caller's ``finally`` then
    removes the temporary copy of the images.
    """
    with subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env
    ) as process:
        try:
            _, stderr = process.communicate()
        except BaseException:
            process.terminate()
            try:
                process.wait(grace_s)
            except subprocess.TimeoutExpired:
                process.kill()
            raise
    return stderr


def _attempt(settings: Settings, task: str, step: Step, work: Path, timeout_s: float) -> _Attempt:
    require_usage_stats_off(settings.totalseg_home)
    metrics, log, output = work / "metrics.json", work / "run.log", work / "output.nii.gz"
    for f in (metrics, log, output):
        f.unlink(missing_ok=True)

    model = [str(settings.totalseg_bin), "-i", str(work / "input.nii.gz"), "-o", str(output)]
    # One thread for resampling and one for export: a multilabel run writes one file, and
    # more workers only hold more copies of the image in memory.
    model += ["--ml", "--task", task, "--nr_thr_resamp", "1", "--nr_thr_saving", "1", *step.arguments]
    command = [str(settings.seg_python), "-I", str(_HERE / "_monitor.py")]
    command += ["--metrics", str(metrics), "--log", str(log)]
    command += ["--min-free-mb", str(step.min_free_mb), "--timeout", str(timeout_s), "--", *model]
    # The CPU step takes the lock too: two jobs would compete for the same system memory.
    if settings.gpu_run:
        command.insert(0, settings.gpu_run)

    stderr = _run_to_the_end(command, _child_env(settings, work))
    if not metrics.is_file():
        raise SegmentationError(f"the job did not start: {stderr.strip()[-500:]}")
    record = {"step": step.name, "preview": step.preview, "min_free_mb": step.min_free_mb}
    record |= json.loads(metrics.read_text(encoding="utf-8"))
    record["command"] = [a.replace(str(work), "<work>") for a in model]
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    # TotalSegmentator goes on without a word in its exit code when it finds no usable GPU.
    record["device"] = "cpu" if step.name == "cpu" or "Running on CPU" in text else "gpu"
    require_usage_stats_off(settings.totalseg_home)
    return _Attempt(record, text)


def _failure_text(attempt: _Attempt, work: Path) -> str:
    return attempt.log.replace(str(work), "<work>").strip()[-800:]


# -- the stage ------------------------------------------------------------


def _weights_identity(info: dict, folders: Sequence[str]) -> tuple[list[dict], str]:
    """Hash every file of the weight folders used, and one hash over the list."""
    root = Path(info["weights_dir"])
    files = [
        {"path": str(p.relative_to(root)), "sha256": sha256_file(p)}
        for f in sorted(set(folders))
        for p in sorted((root / f).rglob("*"))
        if p.is_file()
    ]
    return files, sha256_bytes(json.dumps(files, sort_keys=True).encode())


def _read_output(path: Path, reference: Volume, classes: dict[int, str]) -> np.ndarray:
    out = load_nifti(path)
    if not out.same_grid(reference):
        raise GridMismatch(f"the label map has shape {out.shape}, the image {reference.shape}, or their affines differ")
    if np.sign(out.determinant) != np.sign(reference.determinant):
        raise GridMismatch("the label map has the opposite handedness of the image")
    data = np.asarray(out.data)
    labels = data.astype(np.uint8)
    if not np.array_equal(labels, data):
        raise SegmentationError("the label map holds values that are not label integers")
    unknown = sorted(set(np.unique(labels).tolist()) - {0} - set(classes))
    if unknown:
        raise SegmentationError(f"labels {unknown} are not classes of this task")
    return labels


def segment(
    volume_path: str | Path,
    out_dir: str | Path,
    task: str,
    *,
    only: Sequence[str] | None = None,
    fallback_subset: Sequence[str] | None = None,
    first_step: str = "default",
    allow_preview: bool = True,
    timeout_s: float = 2 * 3600,
    settings: Settings | None = None,
    spine: Literal["auto", "off"] = "auto",
) -> SegmentationResult:
    """Segment a NIfTI volume and write ``labels.nii.gz``, ``structures.json``, ``provenance.json``.

    ``only`` asks for some classes from the start. ``fallback_subset`` names the classes to
    fall back to when memory runs out. ``first_step`` skips earlier steps of the plan.
    With ``spine="auto"`` an MR in which ``total_mr`` found vertebrae goes through the spine model
    as well, if that is installed (:mod:`trasluz.segment.spine`). Then ``spine-1mm.nii.gz`` holds
    its labels on its own grid.
    Raises :class:`SegmentationError` when no step gives a usable label map.
    """
    settings = settings or Settings.from_env()
    volume_path, out_dir = Path(volume_path), Path(out_dir)
    _require_open(task)
    info = introspect(settings, task)
    if info["licence_required"]:
        raise LicenceRequired(f"the installed TotalSegmentator asks for a licence key for {task!r}")
    offered = set(info["classes"].values()) - excluded_classes()
    if bad := sorted((set(only or ()) | set(fallback_subset or ())) - offered):
        raise ValueError(f"not classes offered for task {task!r}: {bad}")

    grid = ModelGrid.of(volume_path, info["weights"]["full_mm"])
    steps, notes = plan_steps(info, grid, only, fallback_subset)
    if first_step not in STEP_ORDER:
        raise ValueError(f"unknown step {first_step!r}")
    steps = [s for s in steps if STEP_ORDER.index(s.name) >= STEP_ORDER.index(first_step)]
    if not allow_preview:
        steps = [s for s in steps if not s.preview]
    if not steps:
        raise SegmentationError(f"no step can run: {'; '.join(notes)}")
    if not _installed(info, steps[0].weights):
        raise WeightsMissing(f"install the weights first: download_weights(settings, {task!r})")

    reference = load_nifti(volume_path)
    if settings.work_dir:
        settings.work_dir.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="ts_", dir=settings.work_dir))
    attempts: list[dict] = []
    try:
        # A fixed name, so that no path of a study appears in a log or a record.
        handed = hand_over(reference, info["weights"]["full_mm"])
        if handed.images is not None:
            save_nifti(handed.images, work / "input.nii.gz")
        elif volume_path.suffix == ".gz":
            shutil.copyfile(volume_path, work / "input.nii.gz")
        else:
            nib.save(nib.load(str(volume_path)), str(work / "input.nii.gz"))
        used: Step | None = None
        for step in steps:
            if not _installed(info, step.weights):
                notes.append(f"{step.name}: left out, its weights are not installed")
                continue
            attempt = _attempt(settings, task, step, work, timeout_s)
            attempts.append(attempt.record)
            if attempt.ok and (work / "output.nii.gz").is_file():
                used = step
                break
            if not attempt.out_of_memory:
                raise SegmentationError(
                    f"step {step.name!r} ended with code {attempt.record['returncode']}: "
                    + _failure_text(attempt, work)
                )
            attempt.record["failure"] = "out of memory"
        if used is None:
            raise SegmentationError(f"every step ran out of memory: {[a['step'] for a in attempts]}")
        labels = _read_output(work / "output.nii.gz", handed.images or reference, info["classes"])
        labels = handed.at_the_slices(labels)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    _fold_excluded(labels, info["classes"])
    label_map = reference.with_data(labels)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / SPINE_FILE).unlink(missing_ok=True)  # of an earlier run
    added = None
    if task == "total_mr" and spine == "auto" and only is None and used.name != "roi_subset":
        added = _add_spine(label_map, info["classes"], volume_path, out_dir, settings)
        if added.used:
            label_map = label_map.with_data(added.labels)
    return _write(
        label_map, info, used, attempts, notes, volume_path, out_dir, only, fallback_subset, handed, added
    )


@dataclass
class _Added:
    """What the spine model added to the result, or why it added nothing."""

    record: dict
    labels: np.ndarray | None = None
    classes: dict[int, str] = field(default_factory=dict)
    models: dict[int, str] = field(default_factory=dict)
    tool: ToolRecord | None = None

    @property
    def used(self) -> bool:
        return self.labels is not None


def _add_spine(
    label_map: Volume, classes: dict[int, str], volume_path: Path, out_dir: Path, settings: Settings
) -> _Added:
    """The spine, level by level, from the first of the two models that gives one.

    TotalSpineSeg first; ``vertebrae_mr`` of TotalSegmentator, which knows vertebrae and sacrum
    only, when that is not installed or fails. Whatever goes wrong is written down, and with
    neither of them ``total_mr`` stands as it is.
    """
    vertebrae = next((i for i, name in classes.items() if name == "vertebrae"), None)
    if vertebrae is None or not np.any(label_map.data == vertebrae):
        return _Added({"used": False, "reason": "the first model found no vertebrae"})
    reasons = {}
    for name, model in ((spine_model.NAME, _spine_by_levels), ("vertebrae_mr", _vertebrae_only)):
        try:
            added = model(label_map, classes, volume_path, out_dir, settings)
        except (SegmentationError, OSError, ValueError) as error:
            reasons[name] = str(error) if isinstance(error, SegmentationError) else type(error).__name__
            continue
        return replace(added, record={"used": True, "not_used": reasons, **added.record})
    return _Added({"used": False, "reason": "; ".join(f"{k}: {v}" for k, v in reasons.items())})


def _spine_by_levels(
    label_map: Volume, classes: dict[int, str], volume_path: Path, out_dir: Path, settings: Settings
) -> _Added:
    where = spine_model.SpineSettings.from_env()
    if where is None:
        raise spine_model.SpineModelFailed("not installed")
    found = spine_model.run(volume_path, label_map, settings, where)
    labels, merged, how = spine_model.merge(
        np.asarray(label_map.data), classes, found.labels, label_map.voxel_volume_mm3
    )
    save_nifti(found.fine, out_dir / SPINE_FILE)
    fine_hash = write_sidecar(out_dir / SPINE_FILE)
    files, weights_hash = spine_model.identity(where)
    version = spine_model.version(where)
    name = f"{spine_model.NAME} {version}"
    tool = ToolRecord(
        name=spine_model.NAME,
        version=version,
        role="segmentation (MR spine)",
        licence=spine_model.LICENCE,
        commercial_use=True,
        checksum=weights_hash,
        parameters={
            "weights": spine_model.WEIGHTS_RELEASE,
            "model_resolution_mm": spine_model.MODEL_MM,
            "soften_mm": spine_model.SOFTEN_MM,
        },
    )
    record = {
        "model": name,
        "weights_sha256": weights_hash,
        "weights": files,
        "model_resolution_mm": spine_model.MODEL_MM,
        "labels_on_its_own_grid": SPINE_FILE,
        "labels_on_its_own_grid_sha256": fine_hash,
        "attempt": found.record,
        **how,
    }
    models = {i: name for i in merged if i > spine_model.OFFSET}
    return _Added(record, labels, merged, models, tool)


def _vertebrae_only(
    label_map: Volume, classes: dict[int, str], volume_path: Path, out_dir: Path, settings: Settings
) -> _Added:
    with tempfile.TemporaryDirectory(prefix="levels_", dir=settings.work_dir) as folder:
        found = segment(
            volume_path, folder, "vertebrae_mr", settings=settings, allow_preview=False, spine="off"
        )
    numbers = {name: i for i, name in spine_model.CLASSES.items()}
    spine = np.zeros(label_map.shape, dtype=np.uint8)
    for s in found.table.structures:
        spine[found.label_map.data == s.label] = numbers[s.key]
    labels, merged, how = spine_model.merge(
        np.asarray(label_map.data), classes, spine, label_map.voxel_volume_mm3
    )
    name = found.table.structures[0].model
    said = found.provenance
    record = {"model": name, "attempt": said["attempts"][-1], **how}
    record |= {k: said[k] for k in ("weights_sha256", "weights", "model_resolution_mm")}
    models = {i: name for i in merged if i > spine_model.OFFSET}
    return _Added(record, labels, merged, models, found.tool)


def _fold_excluded(labels: np.ndarray, classes: dict[int, str]) -> None:
    """Remove the classes that name a disease, in place.

    Their voxels go to the organ they belong to when the table names one and the model
    offers it, so that organ keeps the outline it has in the images. Otherwise they
    become background.
    """
    by_name = {name: int(label) for label, name in classes.items()}
    parents = merged_classes()
    for label, name in classes.items():
        if name in excluded_classes():
            labels[labels == int(label)] = by_name.get(parents.get(name, ""), 0)


def _write(
    label_map: Volume,
    info: dict,
    used: Step,
    attempts: list[dict],
    notes: list[str],
    volume_path: Path,
    out_dir: Path,
    only: Sequence[str] | None,
    fallback_subset: Sequence[str] | None,
    handed: HandedOver,
    added: _Added | None = None,
) -> SegmentationResult:
    versions, task = info["versions"], info["task"]
    classes = added.classes if added and added.used else info["classes"]
    present = [i for i in np.unique(label_map.data).tolist() if i != 0]
    model = f"TotalSegmentator {versions['TotalSegmentator']} {task}" + (" (fast)" if used.preview else "")
    table = build_table(classes, info["snomed"], model, present, added.models if added else None)

    asked = set(only or info["classes"].values())
    if used.name == "roi_subset":
        asked = set(fallback_subset or ())
    if added and added.used:  # labelled by the first model, and then replaced or left out
        asked -= {*added.record["replaced"], *added.record["specks_left_out_mm3"]}
    not_found = sorted(asked - excluded_classes() - {s.key for s in table.structures})
    weights, weights_hash = _weights_identity(info, used.weights)
    resolution = info["weights"]["fast_mm" if used.preview else "full_mm"]
    final = attempts[-1]

    out_dir.mkdir(parents=True, exist_ok=True)
    label_path, table_path = out_dir / "labels.nii.gz", out_dir / "structures.json"
    provenance_path = out_dir / "provenance.json"
    save_nifti(label_map, label_path)
    label_hash = write_sidecar(label_path)
    table.save(table_path)
    table_hash = write_sidecar(table_path)

    tool = ToolRecord(
        name="TotalSegmentator",
        version=versions["TotalSegmentator"],
        role=f"segmentation ({info['modality']})",
        licence=LICENCE,
        commercial_use=True,
        checksum=weights_hash,
        parameters={
            "task": task,
            "step": used.name,
            "preview": used.preview,
            "model_resolution_mm": resolution,
            "arguments": " ".join(used.arguments),
            **handed.record,
            "torch": versions["torch"],
            "nnunetv2": versions["nnunetv2"],
        },
    )
    provenance = {
        "stage": "segment",
        "pipeline_version": __version__,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "input_sha256": sha256_file(volume_path),
        "outputs": {label_path.name: label_hash, table_path.name: table_hash},
        "task": task,
        "step": used.name,
        "preview": used.preview,
        "model_resolution_mm": resolution,
        **handed.record,
        "versions": versions,
        "gpu": info["gpu"],
        "weights_sha256": weights_hash,
        "weights": weights,
        "device": final["device"],
        "wall_s": final["wall_s"],
        "attempts": attempts,
        "steps_left_out": notes,
        "not_labelled": not_found,
        "classes_never_kept": sorted(excluded_classes()),
        "classes_merged_into_their_organ": merged_classes(),
        "classes_without_authored_name": unnamed_classes(classes.values()),
        "names_status": names_review_status(),
        "tasks_that_need_a_licence_and_are_not_used": info["licensed_tasks"],
        "usage_statistics": "off",
        "tool": tool.model_dump(),
        "spine_model": added.record if added else {"used": False, "reason": "not asked for"},
        "model_by_structure": {s.key: s.model for s in table.structures},
    }
    provenance_path.write_text(json.dumps(provenance, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_sidecar(provenance_path)
    return SegmentationResult(
        label_map,
        table,
        tool,
        provenance,
        label_path,
        table_path,
        provenance_path,
        used.preview,
        not_found,
        [added.tool] if added and added.tool else [],
    )


__all__ = [
    "GridMismatch",
    "LicenceRequired",
    "SegmentationResult",
    "WeightsMissing",
    "download_weights",
    "introspect",
    "plan_steps",
    "segment",
]
