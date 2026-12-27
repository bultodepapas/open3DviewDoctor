"""A study as the bench sees it: every series with the model's labels drawn on it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cached_property

import numpy as np

from trasluz.core.volume import Volume
from trasluz.fuse.register import Registration, register
from trasluz.prepare.interpolate import slice_axis_of
from trasluz.verify.image_edges import blur

_DIRECTIONS = ("sagittal", "coronal", "axial")


@dataclass(frozen=True)
class View:
    """One series. ``labels`` lie on the grid of ``image`` and use the numbers of the case."""

    id: str
    image: Volume
    labels: Volume
    sequence: str | None = None

    def __post_init__(self) -> None:
        if not self.image.same_grid(self.labels):
            raise ValueError(f"the labels of {self.id} are not on the grid of its image")

    @cached_property
    def axis(self) -> int:
        return slice_axis_of(self.image)

    @cached_property
    def direction(self) -> str:
        return _DIRECTIONS[int(np.abs(self.image.direction[:, self.axis]).argmax())]

    @cached_property
    def pixel_mm(self) -> float:
        return float(np.sort(self.image.spacing)[1])

    @cached_property
    def interval_mm(self) -> float:
        return float(self.image.spacing[self.axis])

    @cached_property
    def soft(self) -> Volume:
        """The image as ``edge_agreement`` reads it."""
        return blur(self.image)

    def only(self, labels: list[int]) -> Volume:
        data = self.labels.data
        return self.labels.with_data(np.where(np.isin(data, labels), data, 0).astype(data.dtype))


@dataclass
class Case:
    """``views[0]`` is home: the series the measured model was built from. Points of a model are in
    its LPS millimetres; ``to(view)`` takes them to where another series saw the same tissue."""

    views: tuple[View, ...]
    names: Mapping[int, str]
    model_mm: float = 1.5
    _moved: dict[str, Registration] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if len({v.id for v in self.views}) != len(self.views) or not self.views:
            raise ValueError("a case needs views with different ids")

    @property
    def home(self) -> View:
        return self.views[0]

    def view(self, view_id: str) -> View:
        for v in self.views:
            if v.id == view_id:
                return v
        raise KeyError(view_id)

    def label(self, key: str) -> int:
        for label, name in self.names.items():
            if name == key:
                return label
        raise KeyError(key)

    def moved(self, view_id: str) -> Registration:
        """How the person lay in another series, against home. Found once, from every structure."""
        if view_id == self.home.id:
            return Registration(np.eye(4), True, "home", 0.0, 0.0, 0.0)
        if view_id not in self._moved:
            mask = np.isin(self.home.labels.data, list(self.names))
            self._moved[view_id] = register(self.home.image, self.view(view_id).image, mask)
        return self._moved[view_id]
