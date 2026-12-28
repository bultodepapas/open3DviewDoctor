"""What the model looks like beside the images it came from: a picture, and the numbers behind it.

Every look is one of the reviewed templates of ``trasluz.simulate.looks``. The caller chooses among
ids, slice numbers and sides; there is no free text and no free camera. ``scan=False`` leaves out
every pixel of the study: the contours stand on black, beside the outline of the label map. The
numbers are the same either way, because scripts measure them and not whoever looks.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

import numpy as np

from trasluz.core.volume import load_nifti
from trasluz.mesh import TriangleMesh
from trasluz.simulate import looks, project
from trasluz.simulate.edges import edges_near, shift_of
from trasluz.simulate.picture import BEFORE, Picture
from trasluz.simulate.section import rim
from trasluz.simulate.spot import spot_look
from trasluz.simulate.study import Series, series_of

from .classes import INFERRED, classify
from .places import Place
from .rundir import RunFolder

Kind = Literal["slice", "montage", "simulated", "surface", "shadow"]
#: Parts and slices that one look takes: more cannot be told apart in one picture.
MAX_PARTS, MAX_SLICES = 8, 12
#: Told apart without red and green side by side, and by lightness.
COLOURS = (
    (255, 176, 0), (0, 220, 170), (255, 120, 200), (240, 240, 110),
    (200, 160, 255), (160, 230, 90), (255, 140, 90), (120, 220, 255),
)  # fmt: skip
SHADOW_PIXEL_MM = 0.8


class NotShown(ValueError):
    """The look cannot be made. ``code`` is one of the phrases' keys in the section ``look``."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


Given = dict[str, tuple[TriangleMesh, str, str]]
"""Id to (the surface now, the structure's key, the part's role)."""


class Eyes:
    """Looks at the parts of one workspace, or of one candidate."""

    def __init__(self, run: RunFolder, parents: dict[str, TriangleMesh] | None = None):
        """``parents``: for the id of a separate part, the structure it belongs to as it is now. It
        is drawn with the part, and no number is about it."""
        self.run, self.parents = run, parents or {}
        self._series: list[Series] | None = None

    @property
    def series(self) -> list[Series]:
        if self._series is None:
            try:
                self._series = series_of(self.run.path, self.run.labels)
            except (OSError, ValueError):
                self._series = []
        return self._series

    def one(self, wanted: str | None) -> Series:
        """The series asked for; without a wish the one that the model was built from."""
        if not self.series:
            raise NotShown("no_images")
        found = [s for s in self.series if (s.id == wanted if wanted else s.source)]
        if not found:
            raise NotShown("unknown_series" if wanted else "no_images")
        return found[0]

    def _before(self, key: str, role: str) -> TriangleMesh | None:
        return self.run.measured(key) if role in ("surface", "estimate") else None

    def _parts(self, given: Given) -> list[looks.Part]:
        return [
            looks.Part(i, mesh, COLOURS[n % len(COLOURS)], _other(self._before(key, role), mesh))
            for n, (i, (mesh, key, role)) in enumerate(given.items())
        ] + [looks.Part(f"{i} main", self.parents[i], BEFORE) for i in given if i in self.parents]

    def _mask(self, series: Series, number: int, key: str) -> np.ndarray | None:
        """The structure's pixels on the slice; None for a series that has no label map."""
        if not series.source:
            return None
        labels = np.take(self.run.labels.data, number - 1, axis=series.axis)
        return labels == self.run.structure(key).label

    def _on(self, given: Given, series: Series) -> tuple[int, int]:
        """The first and the last slice that the parts can reach."""
        at = np.concatenate([series.heights(mesh.points) for mesh, _, _ in given.values()])
        low, high = max(int(np.ceil(at.min())), 1), min(int(np.floor(at.max())), series.count)
        if low > high:
            raise NotShown("not_on_a_slice")
        return low, high

    # -- slices ----------------------------------------------------------------

    def slice(
        self, given: Given, *, series: str | None = None, number: int | None = None,
        scan: bool, simulated: bool = False,
    ) -> tuple[Picture, list[dict]]:  # fmt: skip
        v = self.one(series)
        low, high = self._on(given, v)
        number = (low + high) // 2 if number is None else number
        if not 1 <= number <= v.count:
            raise NotShown("no_such_slice")
        parts = self._parts(given)
        if simulated:
            if not scan:
                raise NotShown("needs_scan")
            picture = looks.simulated_look(v, number, parts)
        else:
            picture = looks.slice_look(v, number, parts, scan=scan, masks=self._masks(given, v, number))
        return picture, self._numbers(given, v, [number])

    def montage(
        self, given: Given, *, series: str | None = None, slices: Sequence[int] = (), scan: bool
    ) -> tuple[Picture, list[dict]]:
        v = self.one(series)
        low, high = self._on(given, v)
        if any(not 1 <= n <= v.count for n in slices):
            raise NotShown("no_such_slice")
        chosen = list(slices) or sorted(
            {int(n) for n in np.linspace(low, high, min(high - low + 1, MAX_SLICES)).round()}
        )
        masks = {n: self._masks(given, v, n) for n in chosen}
        picture = looks.montage(v, chosen, self._parts(given), scan=scan, masks=masks)
        return picture, self._numbers(given, v, chosen)

    def _masks(self, given: Given, v: Series, number: int) -> dict[str, np.ndarray]:
        found = {i: self._mask(v, number, key) for i, (_, key, _) in given.items()}
        return {i: m for i, m in found.items() if m is not None}

    def _numbers(self, given: Given, v: Series, slices: Sequence[int]) -> list[dict]:
        out = []
        for i, (mesh, key, role) in given.items():
            before = _other(self._before(key, role), mesh)
            for n in slices:
                mask = self._mask(v, n, key)
                row = looks.slice_numbers(v, n, mesh, mask)
                if not row["contour_mm"] and not (mask is not None and mask.any()):
                    continue
                row = {"id": i} | row
                if not v.source:  # the person may have moved between the two series
                    plane = v.plane(n)
                    line = rim(mesh, plane)
                    moved = shift_of(edges_near(plane.image, plane.pitch, line, looks.REACH_MM), line)
                    if np.isfinite(moved).all():
                        row["shifted_mm"] = round(float(np.linalg.norm(moved)), 3)
                if before is not None:
                    was = looks.slice_numbers(v, n, before, mask)
                    row |= {f"{k}_before": was[k] for k in _COMPARED if was.get(k) is not None}
                out.append(row)
        return out

    # -- the surface --------------------------------------------------------------

    def surface(
        self, given: Given, *, side: str = "front", classes: bool = False
    ) -> tuple[Picture, list[dict]]:
        """One structure, before and now. With ``classes``, coloured by what each point rests on."""
        if len(given) != 1:
            raise NotShown("one_structure")
        ((i, (mesh, key, role)),) = given.items()
        before = _other(self._before(key, role), mesh)
        e = self.run.evidence(key)
        if role in ("ghost", "completion", "inferred"):
            of = np.full(len(mesh.points), INFERRED)
        else:
            of = classify(mesh.points, [e]).of
        picture = looks.surface_look(
            mesh, side, before=before, classes=of if classes else None,
            colour=self.run.structure(key).colour, beside=self.parents.get(i),
        )  # fmt: skip
        share = np.bincount(of, minlength=3) / len(of)
        names = ("points_seen_pct", "points_between_pct", "points_inferred_pct")
        return picture, [
            {"id": i, **{n: round(100 * float(s), 1) for n, s in zip(names, share, strict=True)}}
        ]

    # -- the place where a check found the most --------------------------------------

    def spot(
        self, given: Given, place: Place, *, scan: bool, refused: bool
    ) -> tuple[Picture, list[dict]]:
        """The contours on the slice through the place, and the surface around it."""
        if len(given) != 1:
            raise NotShown("one_structure")
        ((i, (mesh, key, role)),) = given.items()
        v, e = self.one(None), self.run.evidence(key)
        whole = role in ("surface", "estimate")
        off = None
        if whole:
            outside, inside = e.distance_to_evidence(mesh.points)
            off = (outside > e.pixel_mm).astype(int) - (inside > e.pixel_mm)
        near = int(np.clip(np.rint(v.heights(place.point[None])[0]), 1, v.count))
        numbers = range(max(near - 1, 1), min(near + 1, v.count) + 1)
        picture = spot_look(
            v, place.point, mesh, scan=scan, refused=refused, off=off,
            masks={n: self._mask(v, n, key) for n in numbers},
            before=self._before(key, role), beside=None if whole else self.parents.get(i),
            colour=self.run.structure(key).colour,
        )  # fmt: skip
        picture.facts.update(
            check=place.check, value=round(place.value, 3), over_its_limit=place.over,
            limit=None if place.limit is None else round(place.limit, 3),
            also_over_but_about_the_whole_shape=list(place.without_a_place) or None,
        )
        return picture, self._numbers(given, v, [near])

    # -- shadows ---------------------------------------------------------------------

    def shadow(
        self, given: Given, *, side: Literal["front", "right_side"] = "front", scan: bool
    ) -> tuple[Picture, list[dict]]:
        """The outlines of the model's shadow, on the projection of the CT that it was made from.

        An MR has no projection that looks like a radiograph: its bright tissues are not the dense
        ones. There the shadow is drawn on the model's own thickness, and nothing is compared.
        """
        points = np.concatenate([mesh.points for mesh, _, _ in given.values()])
        low, high = points.min(axis=0), points.max(axis=0)
        across = high[0] - low[0] if side == "front" else high[1] - low[1]
        size = (1.25 * (high[2] - low[2]) + 60, 1.25 * across + 60)
        view = project.standard_view(side, (low + high) / 2, size, SHADOW_PIXEL_MM)
        source = next((s for s in self.series if s.source), None)
        image = None
        if source is not None and source.modality == "CT":
            image = project.attenuation(load_nifti(source.volume_path), view, step_mm=1.0)
        parts = self._parts(given)
        picture = looks.shadow_look(image if scan else None, view, parts)
        picture.facts["seen_from"] = side
        if image is None:
            picture.facts["compared_with"] = "nothing: only a CT has a projection like a radiograph"
            return picture, []
        rows = []
        for part in parts:
            row = {"id": part.id} | looks.shadow_numbers(image, view, part.mesh)
            if part.before is not None:
                was = looks.shadow_numbers(image, view, part.before)
                row |= {f"{k}_before": was[k] for k in ("edge_mean_mm",) if was.get(k) is not None}
            row["compared_with"] = "the projection of the CT itself, edges within 4 mm"
            rows.append(row)
        return picture, rows


_COMPARED = ("outline_mean_mm", "outline_p95_mm", "outline_overlap_pct", "edge_mean_mm")


def _other(before: TriangleMesh | None, now: TriangleMesh) -> TriangleMesh | None:
    """None when nothing has changed: then there is nothing to put beside it."""
    if before is None:
        return None
    same = np.array_equal(before.triangles, now.triangles) and np.allclose(before.points, now.points)
    return None if same else before
