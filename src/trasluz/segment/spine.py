"""The spine of an MR, level by level: a second model after ``total_mr``.

``total_mr`` gives all vertebrae one label and all discs another. When it has found a spine and
TotalSpineSeg is installed (its own environment, a subprocess, no network), that model runs on
the same images and its result replaces the spine of ``total_mr``: each vertebra, each disc, the
sacrum, the cord and the canal around it, as structures of their own. The rest (muscles, vessels,
organs) stays as ``total_mr`` gave it.

Rules, all in :func:`merge`:

- **A voxel that both claim** goes to the spine model.
- **The spine of the first model is taken out where the second one replaces it**, also where the
  second one left it empty: two outlines of one bone must not stand side by side.
- **The result has to agree with the first model.** The two were trained on different data. If the
  spine model does not cover most of the vertebrae that ``total_mr`` saw, or finds fewer than two,
  its result is dropped and ``total_mr`` stands alone.
- **Crumbs are left out**: less than ``CRUMB_ML`` of a structure of the first model, less than
  ``ORGAN_CRUMB_ML`` of a large organ, less than ``SPINE_CRUMB_ML`` of the spine model. On a spine
  scan these are specks at the edge of the images, often with the wrong name. The record lists
  them. Gate 2 then has no organ to compare sides with and says so; a speck is no witness.

Nothing here can stop a run: whatever goes wrong, the result of ``total_mr`` is used and the
record says why.

The names of the levels are the model's estimate and the structure names say so.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import ndimage

from trasluz.core.hashing import sha256_bytes, sha256_file
from trasluz.core.volume import Volume, load_nifti

from .settings import SegmentationError, Settings

NAME = "TotalSpineSeg"
#: The release the weights belong to, and the version of the program that was measured.
WEIGHTS_RELEASE = "r20260730"
LICENCE = "LGPL-3.0 (code and weights, run as a separate program)"
MODEL_MM = 1.0
#: GPU memory to ask for. Measured peak on the lab's RTX 3060 Ti: see
#: docs/research/11-spine-segmentation.md.
MIN_FREE_MB = 6000

#: Labels of the spine model are kept apart from those of ``total_mr`` (1 to 50) by this much.
OFFSET = 100

#: What ``total_mr`` calls the parts that the spine model replaces.
REPLACED = ("vertebrae", "intervertebral_discs", "spinal_cord", "sacrum")

#: Share of the vertebrae of ``total_mr`` that the spine model has to cover to be believed.
MIN_COVERED = 0.5
MIN_VERTEBRAE = 2
#: Less than this of a structure of ``total_mr`` is a speck. The smallest it knows, an adrenal
#: gland, is several times larger.
CRUMB_ML = 1.0
#: Organs of well over 100 mL in an adult. A few millilitres "of liver" beside a spine is a guess
#: of the model: in one public scan such a speck lay on the wrong side and stopped the run.
LARGE_ORGANS = frozenset(
    {"liver", "spleen", "kidney_left", "kidney_right", "lung_left", "lung_right", "heart", "brain"}
)
ORGAN_CRUMB_ML = 5.0
#: Of a vertebra, a disc or the sacrum: what is left when it only just touches the images.
SPINE_CRUMB_ML = 0.1
#: Blur of the 1 mm labels before they are read on the finer grid of the images, in mm.
SOFTEN_MM = 0.6

_CERVICAL = [f"C{i}" for i in range(1, 8)]
_THORACIC = [f"T{i}" for i in range(1, 13)]
_LUMBAR = [f"L{i}" for i in range(1, 7)]


_ROW = [*_CERVICAL, *_THORACIC, *_LUMBAR]


def _classes() -> dict[int, str]:
    """The labels of TotalSpineSeg, as its README and its source list them."""
    out = {1: "spinal_cord", 2: "spinal_canal", 50: "sacrum"}
    for first, levels in ((11, _CERVICAL), (21, _THORACIC), (41, _LUMBAR)):
        out |= {first + i: f"vertebrae_{level}" for i, level in enumerate(levels)}
    # A disc is numbered after the vertebra above it: C2 63 to C6 67, C7 71 to T11 82, T12 91 to
    # L5 96, and 100 for the one above the sacrum.
    for first, top, bottom in ((63, "C2", "C6"), (71, "C7", "T11"), (91, "T12", "L5")):
        start, stop = _ROW.index(top), _ROW.index(bottom)
        for i in range(start, stop + 1):
            out[first + i - start] = f"intervertebral_disc_{_ROW[i]}_{_ROW[i + 1]}"
    return out | {100: "intervertebral_disc_L5_S1"}


CLASSES = _classes()
#: With a sixth lumbar vertebra the last disc lies under that one.
_L6, _LAST_DISC = 46, 100


def names_of(labels: set[int]) -> dict[int, str]:
    """The structures that the numbers of one result stand for."""
    out = {i: CLASSES[i] for i in sorted(labels) if i}
    if _L6 in out and _LAST_DISC in out:
        out[_LAST_DISC] = "intervertebral_disc_L6_S1"
    return out


class SpineModelFailed(SegmentationError):
    """The spine model gave nothing that may be used. The caller goes on without it."""


@dataclass(frozen=True)
class SpineSettings:
    """Where the spine model is installed."""

    program: Path
    data_dir: Path

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> SpineSettings | None:
        """None: not installed, which is not an error."""
        e = os.environ if env is None else env
        program, data = e.get("TRASLUZ_SPINE_BIN"), e.get("TRASLUZ_SPINE_DATA")
        if not program or not data:
            return None
        return cls(Path(program), Path(data))

    @property
    def weights_dir(self) -> Path:
        return self.data_dir / "nnUNet" / "results" / WEIGHTS_RELEASE

    def missing(self) -> str | None:
        """What is not there. The program would download weights by itself; a job never does."""
        if not self.program.is_file():
            return "the program of the spine model is not installed"
        steps = ("Dataset101_TotalSpineSeg_step1", "Dataset102_TotalSpineSeg_step2")
        if not all(any((self.weights_dir / s).rglob("checkpoint_*.pth")) for s in steps):
            return "the weights of the spine model are not installed"
        return None


@dataclass
class SpineLabels:
    """What the spine model gave."""

    labels: np.ndarray  # on the grid of the images, numbered as in ``CLASSES``
    fine: Volume  # the same on the model's own 1 mm grid
    record: dict


def run(volume_path: Path, reference: Volume, settings: Settings, spine: SpineSettings) -> SpineLabels:
    """Run the model on one volume. Raises :class:`SpineModelFailed`."""
    from .totalseg import _HERE, _run_to_the_end  # the job is run and watched in the same way

    if reason := spine.missing():
        raise SpineModelFailed(reason)
    if settings.work_dir:
        settings.work_dir.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="spine_", dir=settings.work_dir))
    try:
        # A fixed name, so that no path of a study appears in a log or a record.
        source = work / ("input.nii.gz" if volume_path.suffix == ".gz" else "input.nii")
        shutil.copyfile(volume_path, source)
        metrics, log, out = work / "metrics.json", work / "run.log", work / "out"
        model = [str(spine.program), str(source), str(out), "--iso", "--keep-only", "step2_output"]
        model += ["--data-dir", str(spine.data_dir), "--max-workers", "2", "--max-workers-nnunet", "1"]
        model += ["--quiet"]
        command = [str(settings.seg_python), "-I", str(_HERE / "_monitor.py")]
        command += ["--metrics", str(metrics), "--log", str(log)]
        command += ["--min-free-mb", str(MIN_FREE_MB), "--timeout", "1800", "--", *model]
        if settings.gpu_run:
            command.insert(0, settings.gpu_run)
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
        stderr = _run_to_the_end(command, env | {"TMPDIR": str(work)})
        if not metrics.is_file():
            raise SpineModelFailed(f"the job did not start: {stderr.strip()[-300:]}")
        record = json.loads(metrics.read_text(encoding="utf-8"))
        hidden = {str(work): "<work>", str(spine.data_dir): "<weights>"}
        record["command"] = [_without(a, hidden) for a in model[1:]]
        result = next((out / "step2_output").glob("*.nii.gz"), None) if out.is_dir() else None
        if record["returncode"] != 0 or result is None:
            text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
            if record["returncode"] == 75:
                raise SpineModelFailed("too little free GPU memory for the spine model")
            last = _without(text, hidden).strip().splitlines()[-1:] or ["no message"]
            raise SpineModelFailed(
                f"the spine model ended with code {record['returncode']}: {last[0][-200:]}"
            )
        fine = load_nifti(result)
        data = np.asarray(fine.data)
        labels = data.astype(np.uint8)
        unknown = set(np.unique(labels).tolist()) - {0} - set(CLASSES)
        if not np.array_equal(labels, data) or unknown:
            raise SpineModelFailed(f"the spine model gave labels that are not its own: {sorted(unknown)}")
        fine = fine.with_data(labels)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return SpineLabels(to_grid(fine, reference), fine, record)


def _without(text: str, hidden: Mapping[str, str]) -> str:
    for path, name in hidden.items():
        text = text.replace(path, name)
    return text


def to_grid(fine: Volume, reference: Volume, soften_mm: float = SOFTEN_MM) -> np.ndarray:
    """The labels of ``fine`` read at the voxel centres of ``reference``.

    Taking the nearest label would print the 1 mm steps of the model's grid into images with
    finer pixels. Instead each label is blurred a little and read by linear interpolation. A
    voxel takes the label that reaches one half there; where only several labels together do,
    it takes the nearest one, so that no gap opens between a vertebra and its disc.
    """
    # Index in ``reference`` to index in ``fine``.
    to_fine = np.linalg.inv(fine.affine) @ reference.affine
    best = np.full(reference.shape, 0.5, dtype=np.float32)
    out = np.zeros(reference.shape, dtype=np.uint8)
    sigma = soften_mm / np.asarray(fine.spacing)
    data = np.asarray(fine.data)
    corner = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    total = np.zeros(reference.shape, dtype=np.float32)
    for label, box in enumerate(ndimage.find_objects(data), start=1):
        if box is None:
            continue
        low = np.array([max(0, s.start - 4) for s in box])
        high = np.array([min(n, s.stop + 4) for s, n in zip(box, data.shape, strict=True)])
        part = (data[tuple(slice(a, b) for a, b in zip(low, high, strict=True))] == label).astype(np.float32)
        # Beyond the edge of the grid the structure goes on: it is not blurred towards nothing.
        part = ndimage.gaussian_filter(part, sigma, mode="nearest", truncate=3.0)
        # The box of ``reference`` that can see this part.
        seen = (np.linalg.inv(to_fine) @ np.c_[low + corner * (high - 1 - low), np.ones(8)].T)[:3]
        a = np.clip(np.floor(seen.min(axis=1)).astype(int), 0, reference.shape)
        b = np.clip(np.ceil(seen.max(axis=1)).astype(int) + 1, 0, reference.shape)
        if np.any(b <= a):
            continue
        window = tuple(slice(x, y) for x, y in zip(a, b, strict=True))
        shift = to_fine[:3, :3] @ a + to_fine[:3, 3] - low
        value = ndimage.affine_transform(
            part, to_fine[:3, :3], shift, output_shape=tuple(b - a), order=1, mode="nearest"
        )
        # ``nearest`` repeats the border of the box outwards; only points inside the grid count.
        inside = _inside(to_fine, a, b - a, data.shape)
        value = np.where(inside, value, 0.0).astype(np.float32)
        total[window] += value
        ahead = value > best[window]
        out[window][ahead] = label
        best[window][ahead] = value[ahead]
    return _fill_seams(out, total, data, to_fine)


def _inside(to_fine: np.ndarray, start: np.ndarray, size: np.ndarray, shape: tuple[int, ...]) -> np.ndarray:
    grid = np.meshgrid(*(np.arange(n) for n in size), indexing="ij", sparse=True)
    ok = np.ones(tuple(size), dtype=bool)
    for row in range(3):
        at = to_fine[row, 3] + sum(to_fine[row, c] * (grid[c] + start[c]) for c in range(3))
        ok &= (at >= -0.5) & (at <= shape[row] - 0.5)
    return ok


def _fill_seams(out: np.ndarray, total: np.ndarray, data: np.ndarray, to_fine: np.ndarray) -> np.ndarray:
    """Voxels where several labels meet and none reaches one half take the nearest label."""
    at = np.argwhere((out == 0) & (total > 0.5))
    if len(at):
        source = np.rint(at @ to_fine[:3, :3].T + to_fine[:3, 3]).astype(int)
        source = np.clip(source, 0, np.array(data.shape) - 1)
        out[tuple(at.T)] = data[tuple(source.T)]
    return out


def merge(
    labels: np.ndarray, classes: Mapping[int, str], spine: np.ndarray, voxel_mm3: float
) -> tuple[np.ndarray, dict[int, str], dict]:
    """One label map from both. Returns it, its classes and a record of what was decided.

    ``labels`` with ``classes`` is the first model's; ``spine`` holds the numbers of ``CLASSES``.
    Raises :class:`SpineModelFailed` when the two do not agree on where the spine is.
    """
    by_name = {name: label for label, name in classes.items()}
    spine, crumbs = spine.copy(), {}
    for i, name in names_of(set(np.unique(spine).tolist())).items():
        volume = int(np.count_nonzero(spine == i)) * voxel_mm3
        if volume < 1000 * SPINE_CRUMB_ML:
            crumbs[name] = round(volume, 1)
            spine[spine == i] = 0
    found = names_of(set(np.unique(spine).tolist()))
    vertebrae = [i for i, name in found.items() if name.startswith("vertebrae_")]
    if len(vertebrae) < MIN_VERTEBRAE:
        raise SpineModelFailed(f"the spine model found {len(vertebrae)} vertebrae")
    first = labels == by_name["vertebrae"]
    n_first = int(np.count_nonzero(first))
    covered = float(np.count_nonzero(first & (spine > 0)) / n_first) if n_first else 0.0
    if covered < MIN_COVERED:
        raise SpineModelFailed(
            f"the spine model covers {covered:.0%} of the vertebrae that the first model outlined"
        )

    families = {"vertebrae": "vertebrae_", "intervertebral_discs": "intervertebral_disc_"}
    out = labels.copy()
    replaced = []
    for name in REPLACED:
        prefix = families.get(name, name)
        if name in by_name and any(n.startswith(prefix) for n in found.values()):
            out[out == by_name[name]] = 0
            replaced.append(name)
    out[spine > 0] = spine[spine > 0] + OFFSET

    merged = {k: v for k, v in classes.items() if v not in replaced}
    merged |= {i + OFFSET: name for i, name in found.items()}
    for label, name in classes.items():
        volume = int(np.count_nonzero(out == label)) * voxel_mm3
        if 0 < volume < 1000 * (ORGAN_CRUMB_ML if name in LARGE_ORGANS else CRUMB_ML):
            crumbs[name] = round(volume, 1)
            out[out == label] = 0
    record = {
        "rule": "a voxel that both models claim goes to the spine model",
        "replaced": replaced,
        "covered_share_of_first_model": round(covered, 3),
        "specks_left_out_mm3": crumbs,
    }
    return out, merged, record


def identity(spine: SpineSettings) -> tuple[list[dict], str]:
    """Hash of every checkpoint and plan used, and one hash over the list."""
    root = spine.weights_dir
    files = [
        {"path": str(p.relative_to(root)), "sha256": sha256_file(p)}
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.suffix in (".pth", ".json")
    ]
    return files, sha256_bytes(json.dumps(files, sort_keys=True).encode())


def version(spine: SpineSettings) -> str:
    """The installed version, read from the environment of the program."""
    python = spine.program.with_name("python")
    code = "import importlib.metadata as m; print(m.version('totalspineseg'))"
    try:
        said = subprocess.run(
            [str(python), "-I", "-c", code], capture_output=True, text=True, timeout=60, check=False
        ).stdout.strip()
    except OSError:
        return "unknown"
    return said if re.fullmatch(r"[0-9A-Za-z.+-]{1,40}", said) else "unknown"


__all__ = ["CLASSES", "SpineLabels", "SpineModelFailed", "SpineSettings", "merge", "names_of", "run", "to_grid"]
