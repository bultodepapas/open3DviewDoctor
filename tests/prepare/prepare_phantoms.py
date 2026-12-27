"""Analytic solids cut into thick slices. Truth is the solid's formula, never a label map."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from trasluz.core.volume import Volume
from trasluz.phantoms import Cylinder, Sphere, make_grid
from trasluz.verify.roundtrip import mask_surface, surface_samples

PIXEL = 0.5


@dataclass(frozen=True)
class Cone:
    """Tip up, axis along z. ``signed_distance`` is exact at the surface and in sign."""

    tip: tuple[float, float, float]
    height: float
    base_radius: float

    def signed_distance(self, points):
        d = np.asarray(points, dtype=float) - self.tip
        radial = np.linalg.norm(d[..., :2], axis=-1)
        slope = np.hypot(self.height, self.base_radius)
        side = (radial * self.height + d[..., 2] * self.base_radius) / slope
        return np.maximum(side, -self.height - d[..., 2])


@dataclass(frozen=True)
class Half:
    """Half of a solid, cut through its centre. Two of them touch along the cut."""

    solid: object
    normal: tuple[float, float, float]

    def signed_distance(self, points):
        n = np.asarray(self.normal) / np.linalg.norm(self.normal)
        side = (np.asarray(points) - self.solid.centre) @ n
        return np.maximum(self.solid.signed_distance(points), side)


def tilted_cylinder(degrees: float) -> Cylinder:
    a = np.radians(degrees)
    return Cylinder(centre=(0.3, -0.2, 0.4), axis=(np.sin(a), 0, np.cos(a)), radius=7, length=36)


@dataclass(frozen=True)
class Fork:
    """Two rods from one point, in the x-z plane: one outline that becomes two."""

    half_angle_deg: float = 25.0
    radius: float = 4.0

    def signed_distance(self, points):
        a = np.radians(self.half_angle_deg)
        rods = [
            Cylinder((s * 12 * np.tan(a), 0, 0), (s * np.sin(a), 0, np.cos(a)), self.radius, 34)
            for s in (-1, 1)
        ]
        return np.min([r.signed_distance(points) for r in rods], axis=0)


def thick(solids, interval: float, *, phase: float = 0.0, **grid) -> Volume:
    """Labels 1, 2, ... by the solid each voxel centre lies in. ``phase`` moves the slices, in mm."""
    count = int(np.ceil(56 / interval))
    shape = (120, 120, count)
    affine = make_grid(shape, (PIXEL, PIXEL, interval), centre=(0, 0, phase), **grid)
    return Volume(rasterise(solids, shape, affine), affine)


def rasterise(solids, shape, affine) -> np.ndarray:
    empty = Volume(np.zeros(shape, dtype=np.uint8), affine)
    points = empty.index_to_patient(np.moveaxis(np.indices(shape), 0, -1))
    data = empty.data.copy()
    for label, solid in enumerate(solids, start=1):
        data[(solid.signed_distance(points) < 0) & (data == 0)] = label
    return data


def surface_error(volume: Volume, label: int, solid) -> dict[str, float]:
    """Distance from the label's surface to the solid's formula, weighted by area, in mm."""
    mesh = mask_surface(volume.with_data(volume.data == label))
    points, area = surface_samples(mesh, 1.5)
    d = np.abs(solid.signed_distance(points))
    order = np.argsort(d)
    p95 = d[order][np.searchsorted(np.cumsum(area[order]), 0.95 * area.sum())]
    return {"mean": float(d @ area / area.sum()), "p95": float(p95), "max": float(d.max())}


SPHERE = Sphere(centre=(0.3, -0.2, 0.4), radius=20)
