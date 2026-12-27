"""Analytic solids in patient LPS millimetres.

Every solid gives its exact volume, its centre of mass and ``signed_distance``
(negative inside, millimetres). The distance is exact everywhere for Sphere,
Box, Cylinder and Shell, and exact outside or on the surface for BoxUnion.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import numpy as np


class Solid(Protocol):
    @property
    def volume_mm3(self) -> float: ...

    @property
    def centroid_lps(self) -> np.ndarray: ...

    def signed_distance(self, points: np.ndarray) -> np.ndarray: ...

    def describe(self) -> dict: ...


def _vec(v) -> np.ndarray:
    return np.asarray(v, dtype=np.float64)


@dataclass(frozen=True)
class Sphere:
    centre: tuple[float, float, float]
    radius: float

    @property
    def volume_mm3(self) -> float:
        return 4.0 / 3.0 * np.pi * self.radius**3

    @property
    def centroid_lps(self) -> np.ndarray:
        return _vec(self.centre)

    def signed_distance(self, points: np.ndarray) -> np.ndarray:
        return np.linalg.norm(_vec(points) - self.centre, axis=-1) - self.radius

    def describe(self) -> dict:
        return {"shape": "sphere", "centre_lps_mm": list(self.centre), "radius_mm": self.radius}


@dataclass(frozen=True)
class Shell:
    """The space between two concentric spheres."""

    centre: tuple[float, float, float]
    inner_radius: float
    outer_radius: float

    @property
    def volume_mm3(self) -> float:
        return 4.0 / 3.0 * np.pi * (self.outer_radius**3 - self.inner_radius**3)

    @property
    def centroid_lps(self) -> np.ndarray:
        return _vec(self.centre)

    def signed_distance(self, points: np.ndarray) -> np.ndarray:
        r = np.linalg.norm(_vec(points) - self.centre, axis=-1)
        return np.maximum(r - self.outer_radius, self.inner_radius - r)

    def describe(self) -> dict:
        return {
            "shape": "shell",
            "centre_lps_mm": list(self.centre),
            "inner_radius_mm": self.inner_radius,
            "outer_radius_mm": self.outer_radius,
        }


@dataclass(frozen=True)
class Box:
    """A cuboid. The columns of ``axes`` are its edge directions in LPS (default: patient axes)."""

    centre: tuple[float, float, float]
    size: tuple[float, float, float]
    axes: np.ndarray = field(default_factory=lambda: np.eye(3))

    @property
    def volume_mm3(self) -> float:
        return float(np.prod(self.size))

    @property
    def centroid_lps(self) -> np.ndarray:
        return _vec(self.centre)

    def signed_distance(self, points: np.ndarray) -> np.ndarray:
        q = np.abs((_vec(points) - self.centre) @ self.axes) - _vec(self.size) / 2
        outside = np.linalg.norm(np.maximum(q, 0.0), axis=-1)
        return outside + np.minimum(q.max(axis=-1), 0.0)

    def describe(self) -> dict:
        return {
            "shape": "box",
            "centre_lps_mm": list(self.centre),
            "size_mm": list(self.size),
            "axes_lps_columns": np.asarray(self.axes).tolist(),
        }


@dataclass(frozen=True)
class Cylinder:
    """A solid rod with flat ends."""

    centre: tuple[float, float, float]
    axis: tuple[float, float, float]
    radius: float
    length: float

    @property
    def volume_mm3(self) -> float:
        return np.pi * self.radius**2 * self.length

    @property
    def centroid_lps(self) -> np.ndarray:
        return _vec(self.centre)

    def signed_distance(self, points: np.ndarray) -> np.ndarray:
        axis = _vec(self.axis) / np.linalg.norm(self.axis)
        d = _vec(points) - self.centre
        along = d @ axis
        radial = np.linalg.norm(d - along[..., None] * axis, axis=-1)
        q = np.stack([radial - self.radius, np.abs(along) - self.length / 2], axis=-1)
        return np.linalg.norm(np.maximum(q, 0.0), axis=-1) + np.minimum(q.max(axis=-1), 0.0)

    def describe(self) -> dict:
        return {
            "shape": "cylinder",
            "centre_lps_mm": list(self.centre),
            "axis_lps": list(self.axis),
            "radius_mm": self.radius,
            "length_mm": self.length,
        }


@dataclass(frozen=True)
class BoxUnion:
    """Cuboids that touch but do not overlap, so their volumes add up."""

    parts: tuple[Box, ...]

    @property
    def volume_mm3(self) -> float:
        return sum(p.volume_mm3 for p in self.parts)

    @property
    def centroid_lps(self) -> np.ndarray:
        return sum(p.volume_mm3 * p.centroid_lps for p in self.parts) / self.volume_mm3

    def signed_distance(self, points: np.ndarray) -> np.ndarray:
        return np.min([p.signed_distance(points) for p in self.parts], axis=0)

    def describe(self) -> dict:
        return {"shape": "box_union", "parts": [p.describe() for p in self.parts]}
