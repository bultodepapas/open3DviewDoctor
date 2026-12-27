"""Read the same stack with an independent reader and compare geometry and pixels.

Classic series: SimpleITK, which finds, sorts and places the slices with GDCM. Multi-frame
objects: dcm2niix, when it is installed. The second reader never supplies a value; it can only
confirm ours or stop the stack.

On a classic JPEG Lossless series SimpleITK and our reader both decompress with GDCM, so there the
pixel comparison covers slice order, rescale and layout, but not the decompression itself.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import SimpleITK as sitk

from ..core.gates import GateResult, Outcome
from ..core.volume import Volume, load_nifti
from . import tolerances as tol
from .geometry import result
from .stacks import Stack

GEOMETRY = "second_reader_geometry"
PIXELS = "second_reader_pixels"
_TIMEOUT_S = 900


@dataclass(frozen=True)
class Alignment:
    """How another volume's index axes map onto ours, and how far apart the corners are."""

    order: tuple[int, int, int]
    flip: tuple[bool, bool, bool]
    max_corner_mm: float

    def apply(self, data: np.ndarray) -> np.ndarray:
        out = np.transpose(data, self.order)
        return np.flip(out, [axis for axis, f in enumerate(self.flip) if f])


def align(other: Volume, ours: Volume) -> Alignment | None:
    """Match two grids through patient coordinates. None if the shapes cannot match.

    The largest distance between corresponding corner voxel centres is measured, not judged.
    """
    step = np.linalg.inv(ours.affine[:3, :3]) @ other.affine[:3, :3]
    order = tuple(int(np.argmax(np.abs(step[axis]))) for axis in range(3))
    if sorted(order) != [0, 1, 2] or tuple(other.shape[a] for a in order) != ours.shape:
        return None
    flip = tuple(bool(step[axis, order[axis]] < 0) for axis in range(3))
    worst = 0.0
    for corner in np.ndindex(2, 2, 2):
        mine = np.array([c * (n - 1) for c, n in zip(corner, ours.shape, strict=True)], dtype=float)
        theirs = np.zeros(3)
        for axis in range(3):
            n = ours.shape[axis]
            theirs[order[axis]] = n - 1 - mine[axis] if flip[axis] else mine[axis]
        gap = np.linalg.norm(ours.index_to_patient(mine) - other.index_to_patient(theirs))
        worst = max(worst, float(gap))
    return Alignment(order, flip, worst)  # type: ignore[arg-type]


def cross_check(stack: Stack, volume: Volume, *, series_was_split: bool) -> list[GateResult]:
    if any(i.multiframe for i in stack.images):
        return _with_dcm2niix(stack, volume, series_was_split)
    return _with_simpleitk(stack, volume)


def _not_run(message: str, **values) -> list[GateResult]:
    return [
        result(GEOMETRY, "hard", Outcome.NOT_RUN, message, **values),
        result(PIXELS, "hard", Outcome.NOT_RUN, message, **values),
    ]


def _geometry_result(alignment: Alignment | None, reader: str) -> GateResult:
    if alignment is None:
        return result(
            GEOMETRY,
            "hard",
            Outcome.FAIL,
            "A second reader finds another shape or other axes for this stack.",
            reader=reader,
        )
    ok = alignment.max_corner_mm <= tol.READER_CORNER_MM
    return result(
        GEOMETRY,
        "hard",
        Outcome.PASS if ok else Outcome.FAIL,
        "A second reader places the corners of the volume at the same positions."
        if ok
        else "A second reader places the corners of the volume elsewhere.",
        reader=reader,
        largest_corner_distance_mm=round(alignment.max_corner_mm, 6),
        tolerance_mm=tol.READER_CORNER_MM,
    )


# -- SimpleITK ------------------------------------------------------------


def _link_files(stack: Stack, folder: Path) -> None:
    """The stack's files under names that say nothing about their order."""
    for image in stack.images:
        target = folder / f"{image.file.sha256}.dcm"
        try:
            os.symlink(image.file.path.resolve(), target)
        except OSError:
            shutil.copyfile(image.file.path, target)


def _read_simpleitk(stack: Stack) -> Volume:
    warnings_on = sitk.ProcessObject.GetGlobalWarningDisplay()
    sitk.ProcessObject.SetGlobalWarningDisplay(False)
    try:
        with tempfile.TemporaryDirectory(prefix="trasluz-") as tmp:
            _link_files(stack, Path(tmp))
            reader = sitk.ImageSeriesReader()
            names = reader.GetGDCMSeriesFileNames(tmp)
            reader.SetFileNames(names)
            image = reader.Execute()
    finally:
        sitk.ProcessObject.SetGlobalWarningDisplay(warnings_on)
    affine = np.eye(4)
    direction = np.array(image.GetDirection()).reshape(3, 3)
    affine[:3, :3] = direction * np.array(image.GetSpacing())
    affine[:3, 3] = image.GetOrigin()
    return Volume(data=sitk.GetArrayFromImage(image).transpose(2, 1, 0), affine=affine)


def _with_simpleitk(stack: Stack, volume: Volume) -> list[GateResult]:
    reader = f"SimpleITK {sitk.Version.VersionString()}"
    try:
        theirs = _read_simpleitk(stack)
    except Exception:  # noqa: BLE001 - its message holds file names and may hold header values
        message = "The second reader could not read this stack, so it was read by one reader only."
        return [
            result(GEOMETRY, "hard", Outcome.WARN, message, reader=reader),
            result(PIXELS, "hard", Outcome.WARN, message, reader=reader),
        ]
    alignment = align(theirs, volume)
    gates = [_geometry_result(alignment, reader)]
    if alignment is not None:
        gates.append(_exact_pixels(alignment.apply(theirs.data), stack, volume, reader))
    return gates


def _exact_pixels(theirs: np.ndarray, stack: Stack, volume: Volume, reader: str) -> GateResult:
    """GDCM ignores the rescale of MR images, so stored values are an accepted match too."""
    ours = volume.data.astype(np.float64)
    difference, compared = _largest_difference(ours, theirs), "rescaled values"
    if difference > _pixel_tolerance(ours):
        slope = np.array([f.slope for f in stack.frames])
        intercept = np.array([f.intercept for f in stack.frames])
        stored = (ours - intercept) / slope
        d = _largest_difference(stored, theirs)
        if d <= _pixel_tolerance(ours) / float(np.min(np.abs(slope))):
            ours, difference, compared = stored, d, "stored values"
    ok = compared == "stored values" or difference <= _pixel_tolerance(ours)
    return result(
        PIXELS,
        "hard",
        Outcome.PASS if ok else Outcome.FAIL,
        "A second reader finds the same voxel values."
        if ok
        else "A second reader finds other voxel values.",
        reader=reader,
        compared=compared,
        largest_difference=float(f"{difference:.4g}"),
        mean_ours=float(f"{ours.mean():.8g}"),
        mean_second_reader=float(f"{theirs.mean():.8g}"),
    )


def _largest_difference(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.max(np.abs(a - b)))


def _pixel_tolerance(values: np.ndarray) -> float:
    """Room for float32 rounding only."""
    return 1e-3 + 1e-6 * float(np.max(np.abs(values)))


# -- dcm2niix -------------------------------------------------------------


def find_dcm2niix() -> str | None:
    return shutil.which(os.environ.get("TRASLUZ_DCM2NIIX", "dcm2niix"))


def _with_dcm2niix(stack: Stack, volume: Volume, series_was_split: bool) -> list[GateResult]:
    binary = find_dcm2niix()
    if binary is None:
        return _not_run("No second reader for multi-frame images is installed here.")
    converted = _run_dcm2niix(binary, stack)
    if not converted:
        return _not_run("The second reader refused to convert this series.", reader="dcm2niix")
    pairs = [(a, v) for v in converted if (a := align(v, volume)) is not None]
    best = min(pairs, key=lambda p: p[0].max_corner_mm, default=None)
    if series_was_split and (best is None or best[0].max_corner_mm > tol.READER_CORNER_MM):
        # It does not split series the way we do, so its volumes need not include this stack.
        return _not_run(
            "The second reader does not produce this stack on its own.", reader="dcm2niix"
        )
    gates = [_geometry_result(best[0] if best else None, "dcm2niix")]
    if best is not None:
        gates.append(_linear_pixels(best[0].apply(best[1].data), volume))
    return gates


def _run_dcm2niix(binary: str, stack: Stack) -> list[Volume]:
    """Convert in a private folder that is deleted at once. Its console output is discarded."""
    with tempfile.TemporaryDirectory(prefix="trasluz-") as tmp:
        source, target = Path(tmp, "in"), Path(tmp, "out")
        source.mkdir()
        target.mkdir()
        _link_files(stack, source)
        command = [
            binary,
            "-b",
            "n",
            "-z",
            "n",
            "-m",
            "n",
            "-x",
            "n",
            "-f",
            "v%s",
            "-o",
            str(target),
            str(source),
        ]
        try:
            subprocess.run(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=_TIMEOUT_S,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return []
        out = []
        for path in sorted(target.glob("*.nii")):
            try:
                v = load_nifti(path)
            except ValueError:  # 4D output: not one volume
                continue
            out.append(Volume(data=np.array(v.data), affine=v.affine))
        return out


def linear_agreement(a: np.ndarray, b: np.ndarray) -> float:
    """Pearson correlation of two arrays."""
    x = a.astype(np.float64).ravel()
    y = b.astype(np.float64).ravel()
    x -= x.mean()
    y -= y.mean()
    scale = float(np.linalg.norm(x) * np.linalg.norm(y))
    return float(np.dot(x, y)) / scale if scale > 0 else 0.0


def _linear_pixels(theirs: np.ndarray, volume: Volume) -> GateResult:
    """dcm2niix may apply vendor scaling, so values are compared up to one slope and offset."""
    r = linear_agreement(volume.data, theirs)
    ok = r >= 1 - 1e-6
    return result(
        PIXELS,
        "hard",
        Outcome.PASS if ok else Outcome.FAIL,
        "A second reader finds the same voxel values, up to one scale factor."
        if ok
        else "A second reader finds other voxel values.",
        reader="dcm2niix",
        correlation=round(r, 9),
    )
