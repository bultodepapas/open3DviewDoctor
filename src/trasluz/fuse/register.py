"""Where a second series of the same study lies in the first one: people move between series.

Rigid registration by mutual information (SimpleITK), which compares images of different contrast.
Its result is not believed because it converged. It is run again on every other slice of the first
series, and once more on the rest. The three answers must agree about where the structures are; how
far they differ is the number the record carries.

Deterministic: fixed sampling, one thread per registration.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import SimpleITK as sitk

from trasluz.core.volume import Volume

#: A result that needs more than this is not a movement between two series of one study.
MAX_SHIFT_MM, MAX_TURN_DEG = 15.0, 8.0
#: The largest disagreement accepted between registrations on different slices, in mm.
MAX_DISAGREEMENT_MM = 1.0


@dataclass(frozen=True)
class Registration:
    matrix: np.ndarray
    """4x4, LPS mm: from a point of the first series to the same tissue in the second."""
    accepted: bool
    reason: str
    disagreement_mm: float
    """95th percentile, over points of the structures, of the largest difference between the
    answer from all slices and those from half of them."""
    shift_mm: float
    """How far the middle of the structures moved."""
    turn_deg: float


def to_sitk(volume: Volume) -> sitk.Image:
    image = sitk.GetImageFromArray(volume.data.astype(np.float32).transpose(2, 1, 0))
    image.SetSpacing([float(s) for s in volume.spacing])
    image.SetDirection([float(x) for x in volume.direction.ravel()])
    image.SetOrigin([float(x) for x in volume.origin])
    return image


def _coarser(volume: Volume, pixel_mm: float) -> Volume:
    """Pixels averaged until they are about ``pixel_mm``; slices are left alone."""
    step = np.maximum(np.rint(pixel_mm / np.array(volume.spacing)), 1).astype(int)
    size = np.array(volume.shape) // step * step
    data = volume.data[tuple(slice(0, n) for n in size)].astype(np.float32)
    shape = [x for n, s in zip(size, step, strict=True) for x in (n // s, s)]
    affine = volume.affine.copy()
    affine[:3, 3] = volume.index_to_patient((step - 1) / 2)
    affine[:3, :3] = affine[:3, :3] * step
    return Volume(data.reshape(shape).mean((1, 3, 5)), affine)


def _slices(volume: Volume, axis: int, first: int) -> Volume:
    """Every other slice."""
    affine = volume.affine.copy()
    affine[:3, 3] = volume.index_to_patient(np.eye(3)[axis] * first)
    affine[:3, axis] *= 2
    pick = [slice(None)] * 3
    pick[axis] = slice(first, None, 2)
    return Volume(volume.data[tuple(pick)], affine)


def _solve(fixed: Volume, moving: Volume, mask: Volume, start: np.ndarray, middle) -> np.ndarray:
    transform = sitk.Euler3DTransform()
    transform.SetCenter([float(x) for x in middle])
    transform.SetMatrix([float(x) for x in start[:3, :3].ravel()], 1e-6)
    transform.SetTranslation([float(x) for x in _apply(start, middle) - middle])
    method = sitk.ImageRegistrationMethod()
    method.SetNumberOfThreads(1)
    method.SetMetricAsMattesMutualInformation(48)
    method.SetMetricSamplingStrategy(method.NONE)
    method.SetMetricFixedMask(sitk.Cast(to_sitk(mask) > 0, sitk.sitkUInt8))
    method.SetInterpolator(sitk.sitkLinear)
    method.SetOptimizerAsRegularStepGradientDescent(
        learningRate=1.0, minStep=0.002, numberOfIterations=200, gradientMagnitudeTolerance=1e-8
    )
    method.SetOptimizerScalesFromPhysicalShift()
    method.SetInitialTransform(transform, inPlace=True)
    method.Execute(to_sitk(fixed), to_sitk(moving))
    matrix = np.eye(4)
    turn = np.reshape(transform.GetMatrix(), (3, 3))
    matrix[:3, :3] = turn
    matrix[:3, 3] = np.array(transform.GetTranslation()) + middle - turn @ middle
    # The last bits differ from run to run; nothing here is known to a millionth of a millimetre.
    return np.round(matrix, 9) + 0.0


def _apply(matrix: np.ndarray, points: np.ndarray) -> np.ndarray:
    return points @ matrix[:3, :3].T + matrix[:3, 3]


def register(first: Volume, second: Volume, structures: np.ndarray, pixel_mm: float = 1.2) -> Registration:
    """``structures``: where, on the grid of ``first``, the parts of interest are. Tissue within
    about 15 mm of them decides; the skin and the arms do not."""
    from scipy import ndimage

    at = np.argwhere(structures)
    if len(at) > 4000:
        at = at[np.random.default_rng(0).choice(len(at), 4000, replace=False)]
    points = first.index_to_patient(at)
    middle = points.mean(0)
    near = first.with_data(structures.astype(np.float32))
    small, mask = _coarser(first, pixel_mm), _coarser(near, pixel_mm)
    room = mask.data > 0.2
    sampling = np.where(np.array(mask.spacing) > 3, 1e4, mask.spacing)
    mask = mask.with_data((ndimage.distance_transform_edt(~room, sampling=sampling) < 15).astype(np.uint8))
    moving = _coarser(second, pixel_mm)
    axis = int(np.argmax(first.spacing))

    whole = _solve(small, moving, mask, np.eye(4), middle)
    halves = [
        _solve(_slices(small, axis, n), moving, _slices(mask, axis, n), whole, middle) for n in (0, 1)
    ]
    here = _apply(whole, points)
    apart = np.max([np.linalg.norm(_apply(h, points) - here, axis=1) for h in halves], axis=0)
    disagreement = float(np.percentile(apart, 95))
    turn = float(np.degrees(np.arccos(np.clip((np.trace(whole[:3, :3]) - 1) / 2, -1, 1))))
    shift = float(np.linalg.norm(_apply(whole, middle) - middle))
    reason = "ok"
    if shift > MAX_SHIFT_MM or turn > MAX_TURN_DEG:
        reason = "moved_too_far"
    elif disagreement > MAX_DISAGREEMENT_MM:
        reason = "halves_disagree"
    return Registration(whole, reason == "ok", reason, disagreement, shift, turn)
