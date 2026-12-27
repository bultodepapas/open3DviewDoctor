"""Read the same stack with an independent reader and compare geometry and pixels.

Classic series: SimpleITK, which finds, sorts and places the slices with GDCM. Multi-frame
objects: dcm2niix, when it is installed. The second reader never supplies a value; it can only
confirm ours or stop the stack.

SimpleITK applies the display rule of MONOCHROME1 to the values, which ours keeps as stored. Such a
stack is compared after undoing that exact inversion, and the record says so.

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
from .memory import is_integral
from .stacks import Stack

RAN = "second_reader_ran"
GEOMETRY = "second_reader_geometry"
PIXELS = "second_reader_pixels"
_TIMEOUT_S = 900
_MAGIC = b"DICM"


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
    """No second opinion could be had. That is not a fault of the files, but it limits the tier."""
    return [
        result(RAN, "soft", Outcome.NOT_RUN, message, **values, caps_tier="B"),
        result(GEOMETRY, "hard", Outcome.NOT_RUN, message, **values),
        result(PIXELS, "hard", Outcome.NOT_RUN, message, **values),
    ]


def _could_not_read(reader: str) -> list[GateResult]:
    """Worse than no second reader: one that reads such files every day gave up on this one."""
    message = (
        "The second reader could not read this stack, so nothing confirms what the first one read. "
        "A person must look at the files."
    )
    return [
        result(RAN, "hard", Outcome.FAIL, message, reader=reader),
        result(GEOMETRY, "hard", Outcome.NOT_RUN, message, reader=reader),
        result(PIXELS, "hard", Outcome.NOT_RUN, message, reader=reader),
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
    """The stack's files under names that say nothing about their order.

    A file without the preamble gets one: our reader accepts it as DICOM and SimpleITK does not,
    although nothing in the content differs.
    """
    for image in stack.images:
        source, target = image.file.path, folder / f"{image.file.sha256}.dcm"
        with open(source, "rb") as f:
            whole = f.read(132)[128:] == _MAGIC
        if not whole:
            with open(source, "rb") as f, open(target, "xb") as out:
                out.write(bytes(128) + _MAGIC)
                shutil.copyfileobj(f, out)
            continue
        try:
            os.symlink(source.resolve(), target)
        except OSError:
            shutil.copyfile(source, target)


def _read_simpleitk(stack: Stack) -> tuple[Volume, sitk.Image]:
    """The volume shares its memory with the image, so the caller keeps both."""
    warnings_on = sitk.ProcessObject.GetGlobalWarningDisplay()
    sitk.ProcessObject.SetGlobalWarningDisplay(False)
    try:
        with tempfile.TemporaryDirectory(prefix="trasluz-") as tmp:
            _link_files(stack, Path(tmp))
            reader = sitk.ImageSeriesReader()
            names = reader.GetGDCMSeriesFileNames(tmp)
            reader.SetFileNames(names)
            if not is_integral(stack.frames):
                # Otherwise double precision, which is twice the memory and more than ours has.
                reader.SetOutputPixelType(sitk.sitkFloat32)
            image = reader.Execute()
    finally:
        sitk.ProcessObject.SetGlobalWarningDisplay(warnings_on)
    affine = np.eye(4)
    direction = np.array(image.GetDirection()).reshape(3, 3)
    affine[:3, :3] = direction * np.array(image.GetSpacing())
    affine[:3, 3] = image.GetOrigin()
    data = sitk.GetArrayViewFromImage(image).transpose(2, 1, 0)
    return Volume(data=data, affine=affine), image


def _with_simpleitk(stack: Stack, volume: Volume) -> list[GateResult]:
    reader = f"SimpleITK {sitk.Version.VersionString()}"
    try:
        theirs, _image = _read_simpleitk(stack)  # _image owns the memory of theirs
    except Exception:  # noqa: BLE001 - its message holds file names and may hold header values
        return _could_not_read(reader)
    alignment = align(theirs, volume)
    gates = [_geometry_result(alignment, reader)]
    if alignment is not None:
        gates.append(_exact_pixels(alignment.apply(theirs.data), stack, volume, reader))
    return gates


def _exact_pixels(theirs: np.ndarray, stack: Stack, volume: Volume, reader: str) -> GateResult:
    """GDCM ignores the rescale of MR images, so stored values are an accepted match too.

    Slices are compared one by one: copies of the whole volume in double precision would take ten
    times the memory of the volume itself.
    """
    inverted = all(i.inverted for i in stack.images)
    ways = ["rescaled values", "stored values"]
    if inverted:
        ways = [f"{way}, display inversion undone" for way in ways]
    first: dict[str, float] | None = None
    for way in ways:
        found = _compare(theirs, stack, volume, stored=way.startswith("stored"), inverted=inverted)
        if found["ok"]:
            break
        first = first or found
    else:
        way, found = ways[0], first
    ok = bool(found["ok"])
    return result(
        PIXELS,
        "hard",
        Outcome.PASS if ok else Outcome.FAIL,
        "A second reader finds the same voxel values."
        if ok
        else "A second reader finds other voxel values.",
        reader=reader,
        compared=way,
        largest_difference=float(f"{found['largest']:.4g}"),
        mean_ours=float(f"{found['ours']:.8g}"),
        mean_second_reader=float(f"{found['theirs']:.8g}"),
    )


def _compare(
    theirs: np.ndarray, stack: Stack, volume: Volume, *, stored: bool, inverted: bool
) -> dict[str, float]:
    ok, largest, ours_sum, theirs_sum = True, 0.0, 0.0, 0.0
    for k, f in enumerate(stack.frames):
        ours = volume.data[:, :, k].astype(np.float64)
        other = theirs[:, :, k].astype(np.float64)
        tolerance = _pixel_tolerance(ours)
        slope, intercept = (1.0, 0.0) if stored else (f.slope, f.intercept)
        if stored:
            ours = (ours - f.intercept) / f.slope
            tolerance = tolerance / abs(f.slope)
        if inverted:
            # GDCM turns a stored value v into low + high - v, then applies the rescale.
            other = slope * sum(f.stored_range) + 2 * intercept - other
        difference = np.abs(ours - other)
        ok = ok and bool(np.all(difference <= tolerance))  # what is no number never passes
        largest = max(largest, float(difference.max()))
        ours_sum += float(ours.sum())
        theirs_sum += float(other.sum())
    size = volume.data.size
    return {"ok": ok, "largest": largest, "ours": ours_sum / size, "theirs": theirs_sum / size}


def _pixel_tolerance(values: np.ndarray) -> np.ndarray:
    """Room for float32 rounding only, voxel by voxel: one huge value must not excuse the rest."""
    return 1e-3 + 1e-6 * np.abs(values)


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
            out.append(v)
        return out


def linear_agreement(a: np.ndarray, b: np.ndarray) -> float:
    """Pearson correlation of two arrays, summed slice by slice along the last axis."""
    if a.ndim < 2:
        a, b = a[:, np.newaxis], b[:, np.newaxis]
    mean_a, mean_b = float(a.mean(dtype=np.float64)), float(b.mean(dtype=np.float64))
    ab = aa = bb = 0.0
    for k in range(a.shape[-1]):
        x = a[..., k].astype(np.float64).ravel() - mean_a
        y = b[..., k].astype(np.float64).ravel() - mean_b
        ab, aa, bb = ab + float(x @ y), aa + float(x @ x), bb + float(y @ y)
    scale = float(np.sqrt(aa) * np.sqrt(bb))
    return ab / scale if scale > 0 else 0.0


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
