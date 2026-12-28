"""Prepare only the run's own checked display and requested image planes for the studio."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import nibabel as nib
import numpy as np
import pydicom

from trasluz.core.hashing import sidecar_path, verify_sidecar
from trasluz.core.recipe import Studio
from trasluz.core.report import NOTICE_EN, NOTICE_ES
from trasluz.core.run_folder import inside
from trasluz.ingest.discover import Limits, discover
from trasluz.ingest.quiet import quiet_dicom
from trasluz.tools import pictures

from .blender import find_blender
from .files import write_private

SCRIPT = pictures.VALIDATOR.parent / "scene_export.py"


class SceneError(Exception):
    pass


def command() -> list[str] | None:
    """A fixed, offline template. Nothing from an upload can choose an executable."""
    if not SCRIPT.is_file():
        return None
    python = os.environ.get("TRASLUZ_BPY_PYTHON")
    if not python and (blender := find_blender()):
        return [
            blender,
            "-b",
            "--offline-mode",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "-P",
            str(SCRIPT),
        ]
    if not python and not os.environ.get("TRASLUZ_BLENDER"):
        # The local editable installation of the spine lab has a separate Blender Python.
        python = str(SCRIPT.parents[1] / "data/spine-lab/blender/bin/python")
    if (
        python
        and Path(python).is_absolute()
        and Path(python).is_file()
        and os.access(python, os.X_OK)
    ):
        return [python, "-I", str(SCRIPT)]
    return None


def _card(folder: Path, pixels: np.ndarray, index: int, invert: bool = False) -> None:
    # A display copy only. No header, original path or free text goes into the studio.
    height, width = pixels.shape
    stride = max(1, (max(width, height) + 2047) // 2048)

    # Pick the nearest sample at each output pixel centre, retaining the full image extent.
    def samples(n: int) -> np.ndarray:
        count = (n + stride - 1) // stride
        return ((np.arange(count) + 0.5) * n / count).astype(int)

    values = np.asarray(pixels[np.ix_(samples(height), samples(width))], dtype=np.float32)
    if not np.isfinite(values).all():
        raise SceneError("scene_image")
    low, high = np.percentile(values, [0.5, 99.5])
    grey = np.clip((values - low) / max(high - low, 1e-6), 0, 1)
    np.save(
        folder / f"card{index}.npy", np.float32(1 - grey if invert else grey), allow_pickle=False
    )


def _slices(folder: Path, out: Path, count: int) -> list:
    path = pictures.source_image(out)
    if path is None or not inside(out, sidecar_path(path)):
        raise SceneError("scene_image")
    verify_sidecar(path)
    image = nib.load(path)
    w, h, depth = image.shape
    if w * h > 32_000_000:
        raise SceneError("scene_image")
    to_blender = np.diag([-0.001, -0.001, 0.001, 1]) @ image.affine
    cards = []
    for k in sorted({int(depth * (i + 1) / (count + 1)) for i in range(count)}):
        _card(folder, np.asarray(image.dataobj[:, :, k]).T, len(cards))
        corners = [[x - 0.5, y - 0.5, k, 1] for x, y in ((0, 0), (w, 0), (w, h), (0, h))]
        cards.append((np.asarray(corners) @ to_blender.T)[:, :3].tolist())
    return cards


def _radiograph(folder: Path, source: Path, limits: Limits) -> list:
    files = discover(source, folder / "unpack", limits).files
    if len(files) != 1 or files[0].kind != "dicom" or files[0].path.stat().st_size > 128 << 20:
        raise SceneError("scene_xr")
    with quiet_dicom():
        ds = pydicom.dcmread(files[0].path, force=True)
        if (
            ds.get("Modality") not in ("DX", "CR")
            or int(ds.get("NumberOfFrames", 1)) != 1
            or ds.get("SamplesPerPixel") != 1
            or ds.get("BitsAllocated") not in (8, 16)
            or ds.get("PhotometricInterpretation") not in ("MONOCHROME1", "MONOCHROME2")
            or not 0 < ds.Rows * ds.Columns <= min(limits.max_voxels, 32_000_000)
        ):
            raise SceneError("scene_xr")
        pixels = ds.pixel_array
        if pixels.shape != (ds.Rows, ds.Columns):
            raise SceneError("scene_xr")
        _card(folder, pixels[::-1], 0, ds.PhotometricInterpretation == "MONOCHROME1")
    # A single projection gives no depth or patient-space scale. Preserve display aspect only.
    spacing = (
        ds.get("PixelSpacing")
        or ds.get("ImagerPixelSpacing")
        or ds.get("PixelAspectRatio")
        or (1, 1)
    )
    w, h = ds.Columns * float(spacing[1]), ds.Rows * float(spacing[0])
    if not (np.isfinite([w, h]).all() and w > 0 and h > 0):
        raise SceneError("scene_xr")
    x, z = w / max(w, h) / 2, h / max(w, h) / 2
    return [[[-x, 0, -z], [x, 0, -z], [x, 0, z], [-x, 0, z]]]


def build(
    folder: Path,
    plan: Studio,
    *,
    source: Path | None,
    out: Path | None,
    limits: Limits,
    images: bool,
    slice_only: bool = False,
) -> Path:
    call = command()
    if not call:
        raise SceneError("scene_unavailable")
    work = folder / "studio"
    work.mkdir(mode=0o700)
    cards = []
    if slice_only:
        if out is None or not images:
            raise SceneError("scene_image")
        cards = _slices(work, out.resolve(strict=True), 1)
    elif out is not None:
        out = out.resolve(strict=True)
        model = inside(out, out / "model.glb")
        if not model or not inside(out, sidecar_path(model)):
            raise SceneError("scene_model")
        shutil.copyfile(model, work / "model.glb")
        shutil.copyfile(sidecar_path(model), work / "model.glb.sha256")
        verify_sidecar(work / "model.glb")
        if images and plan.slices:
            cards = _slices(work, out, plan.slices)
    elif source is not None and images:
        cards = _radiograph(folder, source, limits)
        (folder / "card0.npy").replace(work / "card0.npy")
    else:
        raise SceneError("scene_image")
    spec = {
        "studio": plan.model_dump(),
        "cards": cards,
        "projection": out is None,
        "slice_only": slice_only,
        "notice": [NOTICE_EN, NOTICE_ES],
    }
    write_private(work / "plan.json", json.dumps(spec))
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LD_LIBRARY_PATH") if k in os.environ}
    env.update(HOME=str(work), TMPDIR=str(work), OMP_NUM_THREADS="3")
    done = subprocess.run(
        call,
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        timeout=600,
        check=False,
    )
    target = work / "scene.blend"
    if done.returncode or not (work / "checked").is_file() or not target.is_file():
        raise SceneError("scene_failed")
    return target
