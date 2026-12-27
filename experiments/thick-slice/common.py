"""Loading, simulated thick stacks and the measures used by every script here."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import SimpleITK as sitk
from vtkmodules.vtkFiltersCore import vtkImplicitPolyDataDistance

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh, to_polydata
from trasluz.verify.roundtrip import mask_surface, surface_samples, weighted_percentile

DEV = (142, 162, 209)  # used to choose the rule
HELD_OUT = (5, 7, 11, 18, 22)  # looked at only after the rule was fixed


def load_mha(path: Path) -> Volume:
    """MHA as an LPS volume with the slice axis (largest spacing) last."""
    image = sitk.ReadImage(str(path))
    data = sitk.GetArrayFromImage(image).transpose(2, 1, 0)
    affine = np.eye(4)
    affine[:3, :3] = np.reshape(image.GetDirection(), (3, 3)) * np.array(image.GetSpacing())
    affine[:3, 3] = image.GetOrigin()
    return slices_last(Volume(data, affine))


def slices_last(volume: Volume, axis: int | None = None) -> Volume:
    axis = int(np.argmax(volume.spacing)) if axis is None else axis
    order = [a for a in range(3) if a != axis] + [axis]
    return Volume(volume.data.transpose(order), volume.affine[:, [*order, 3]])


def load_mask(root: Path, case: int, series: str) -> Volume:
    volume = load_mha(root / f"case-{case}" / "masks" / f"{case}_{series}.mha")
    return volume.with_data(volume.data.astype(np.uint8))


def crop(volume: Volume, margin: int = 14) -> Volume:
    """In-plane crop to the labelled area. The slice axis is left whole."""
    rows = np.flatnonzero(volume.data.any(axis=(1, 2)))
    cols = np.flatnonzero(volume.data.any(axis=(0, 2)))
    r, c = max(rows[0] - margin, 0), max(cols[0] - margin, 0)
    affine = volume.affine.copy()
    affine[:3, 3] = volume.index_to_patient([r, c, 0])
    return Volume(volume.data[r : rows[-1] + margin + 1, c : cols[-1] + margin + 1], affine)


def thicken(thin: Volume, step: int, phase: int) -> Volume:
    """Every ``step``-th slice, starting at ``phase``: what a perfect outline on thick slices is."""
    affine = thin.affine.copy()
    affine[:3, 2] *= step
    affine[:3, 3] = thin.index_to_patient([0, 0, phase])
    return Volume(thin.data[:, :, phase::step], affine)


def slab(thin: Volume, step: int, phase: int) -> Volume:
    """As ``thicken``, but each slice holds the label most frequent across its whole thickness."""
    thick = thicken(thin, step, phase)
    labels = np.unique(thin.data)
    out = thick.data.copy()
    for n in range(thick.shape[2]):
        k = phase + n * step
        part = thin.data[:, :, max(k - step // 2, 0) : k + step // 2 + 1]
        out[:, :, n] = labels[np.stack([(part == v).sum(axis=2) for v in labels]).argmax(axis=0)]
    return thick.with_data(out)


def covered(thin: Volume, thick: Volume) -> Volume:
    """The thin slices that lie inside the box of the thick stack."""
    ends = [[0, 0, -0.5], [0, 0, thick.shape[2] - 0.5]]
    a, b = sorted(thin.patient_to_index(thick.index_to_patient(ends))[:, 2])
    lo, hi = max(int(np.ceil(a - 1e-6)), 0), min(int(np.floor(b + 1e-6)), thin.shape[2] - 1)
    affine = thin.affine.copy()
    affine[:3, 3] = thin.index_to_patient([0, 0, lo])
    return Volume(thin.data[:, :, lo : hi + 1], affine)


def refined(thick: Volume, data: np.ndarray, n: int) -> Volume:
    """``data`` has ``n`` output slices per slice of ``thick``, inside the same box."""
    affine = thick.affine.copy()
    affine[:3, 2] /= n
    affine[:3, 3] = thick.index_to_patient([0, 0, -(n // 2) / n])
    return Volume(data, affine)


def on_grid(volume: Volume, grid: Volume) -> np.ndarray:
    """Nearest voxel of ``volume`` at every voxel centre of ``grid`` (0 outside)."""
    to = np.linalg.inv(volume.affine) @ grid.affine
    out = np.zeros(grid.shape, dtype=volume.data.dtype)
    ij = np.stack(np.meshgrid(*map(np.arange, grid.shape[:2]), indexing="ij"), axis=-1)
    for k in range(grid.shape[2]):
        p = ij @ to[:3, :2].T + to[:3, 2] * k + to[:3, 3]
        q = np.floor(p + 0.5 + 1e-6).astype(int)
        ok = np.all((q >= 0) & (q < volume.shape), axis=-1)
        out[:, :, k][ok] = volume.data[tuple(q[ok].T)]
    return out


def dice(a: np.ndarray, b: np.ndarray) -> float:
    total = a.sum() + b.sum()
    return float(2 * np.logical_and(a, b).sum() / total) if total else float("nan")


def boundary(volume: Volume, label: int) -> TriangleMesh:
    """The exact voxel boundary of one label: the same surface as the reference mesh."""
    where = np.argwhere(volume.data == label)
    lo, hi = where.min(axis=0), where.max(axis=0) + 1
    affine = volume.affine.copy()
    affine[:3, 3] = volume.index_to_patient(lo)
    part = volume.data[tuple(slice(a, b) for a, b in zip(lo, hi, strict=True))] == label
    return mask_surface(Volume(part, affine))


def _nearest(points: np.ndarray, mesh: TriangleMesh) -> np.ndarray:
    """Vector from each point to the closest point of ``mesh``."""
    tool = vtkImplicitPolyDataDistance()
    tool.SetInput(to_polydata(mesh))
    out, spot = np.empty_like(points), [0.0, 0.0, 0.0]
    for i, p in enumerate(points):
        tool.EvaluateFunctionAndGetClosestPoint(p, spot)
        out[i] = spot
    return out - points


def surface_error(
    mesh: TriangleMesh, truth: TriangleMesh, normal: np.ndarray, side: float, n_points: int = 6000
) -> dict[str, float]:
    """Both directions: area-weighted mean and p95 (the worse direction), largest, and parts.

    ``through`` is the component of the vector to the closest point along the slice normal,
    ``inplane`` the rest. Points are drawn with probability proportional to area from a fixed
    seed, so ``max`` is the largest of the points drawn, not a bound.
    """
    rng = np.random.default_rng(0)
    rows = []
    for source, other in ((mesh, truth), (truth, mesh)):
        points, area = surface_samples(source, side)
        pick = rng.choice(len(points), n_points, p=area / area.sum())
        v = _nearest(points[pick], other)
        through = np.abs(v @ normal)
        whole = np.linalg.norm(v, axis=1)
        inplane = np.sqrt(np.maximum(whole**2 - through**2, 0))
        one = np.ones(n_points)
        rows.append(
            [whole.mean(), through.mean(), inplane.mean()]
            + [weighted_percentile(x, one, 95) for x in (whole, through, inplane)]
            + [whole.max(), through.max()]
        )
    a, b = np.array(rows)
    names = ("mean", "through_mean", "inplane_mean", "p95", "through_p95", "inplane_p95")
    out = {k: float((x + y) / 2 if "mean" in k else max(x, y)) for k, x, y in zip(names, a, b)}
    return out | {"max": float(max(a[6], b[6])), "through_max": float(max(a[7], b[7]))}


def extent(volume: Volume, label: int, normal: np.ndarray) -> tuple[float, float]:
    """First and last outer face of a label along the slice normal, in mm."""
    ks = np.flatnonzero((volume.data == label).any(axis=(0, 1)))
    d = volume.affine[:3, 2]
    lo = (volume.affine[:3, 3] + d * (ks[0] - 0.5)) @ normal
    hi = (volume.affine[:3, 3] + d * (ks[-1] + 0.5)) @ normal
    return float(min(lo, hi)), float(max(lo, hi))


def slice_normal(volume: Volume) -> np.ndarray:
    n = np.cross(volume.affine[:3, 0], volume.affine[:3, 1])
    return n / np.linalg.norm(n)


def structure_class(label: int) -> str:
    return "canal" if label == 100 else "disc" if label > 200 else "vertebra"
