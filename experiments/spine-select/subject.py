"""One person as the pipeline sees them: a thick sagittal series, a starting outline, the reference surface.

``Subject.build`` is the way a run makes a surface (src/trasluz/run.py, stages 4 to 5): outlines moved to the
image's edges, gaps filled, surface nets. The cord counts as part of the canal here, so that the canal
has one wall and not two. ``half`` is the same person with every second slice taken away.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path

import _paths  # noqa: F401
import numpy as np

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume, load_nifti
from trasluz.fuse.own import AS_IS, SHAPED
from trasluz.fuse.register import register
from trasluz.fuse.view import SideView, side_view
from trasluz.mesh import DisplayParameters, TriangleMesh, build_meshes
from trasluz.prepare import filled_grid, interpolate_labels, refine_labels
from trasluz.prepare.refine import RefineParameters

FILL_MM = 1.0
MODEL_MM = 1.5  #: as thick-slice/surfaces.py, and as a run takes it for both starts
CORD, CANAL = "spinal_cord", "spinal_canal"
#: Slot of the v10 statistic: folder. The simulated axial shares its voxels with the home series.
JUDGES = {"t1": "t1", "stir": "t2", "ax1": "ax"}
AXIAL_THICKNESS_MM = 4.0  # thick-slice/series.py; the real series do not say theirs, the interval is used


def table(values) -> StructureTable:
    return StructureTable(
        structures=[
            Structure(label=v, key=f"s{v}", clinical_name=f"s{v}", name_en=f"s{v}", name_es=f"s{v}", model="x")
            for v in map(int, values)
        ]
    )


def group(key: str) -> str:
    if key.startswith("vertebrae_"):
        return "vertebrae"
    return "discs" if key.startswith("intervertebral_disc_") else "canal" if key == CANAL else "other"


def moved(matrix: np.ndarray, points: np.ndarray) -> np.ndarray:
    return points @ matrix[:3, :3].T + matrix[:3, 3]


def read_image(path: Path) -> Volume:
    image = load_nifti(path)
    return image.with_data(image.data.astype(np.float32))


def read_labels(folder: Path) -> tuple[Volume, dict[int, str]]:
    """The label map with the cord counted to the canal, and the names of the labels."""
    labels = load_nifti(folder / "labels.nii.gz")
    names = {s["label"]: s["key"] for s in json.loads((folder / "structures.json").read_text())["structures"]}
    number = {k: v for v, k in names.items()}
    data = labels.data.copy()
    if CORD in number and CANAL in number:
        data[data == number[CORD]] = number[CANAL]
    return labels.with_data(data), names


def every_second(volume: Volume, phase: int) -> Volume:
    affine = volume.affine.copy()
    affine[:3, 3] = volume.index_to_patient([0, 0, phase])
    affine[:3, 2] *= 2
    return Volume(volume.data[:, :, phase::2], affine)


@dataclass
class Subject:
    case: str
    start: str
    image: Volume
    drawn: Volume
    """The model's outlines on the slices, before anything moved them."""
    names: dict[int, str]
    fine: Volume | None
    """The spine model's 1 mm map with the labels of ``drawn``."""
    labels: Volume
    outline: Volume
    cross: tuple[Volume, Volume, Volume, Volume, np.ndarray] | None = None
    """Coronal series: image, labels as drawn, refined labels, outline, LPS here to LPS there."""
    reaches: dict[int, float] | None = None
    phase: int | None = None
    log: dict = field(default_factory=dict)

    @cached_property
    def wanted(self) -> dict[str, int]:
        """Structures that are judged and that this map holds."""
        here = {int(v) for v in np.unique(self.labels.data)}
        ok = ("vertebrae",) if self.start == "ts" else ("vertebrae", "discs", "canal")
        return {k: v for v, k in self.names.items() if v in here and group(k) in ok}

    @cached_property
    def keep(self) -> set[int]:
        return kept(self.names)

    @cached_property
    def grid(self) -> Volume:
        return filled_grid(self.labels, FILL_MM)

    @cached_property
    def model_view(self) -> SideView | None:
        if self.fine is None or self.phase is not None:
            return None  # the model saw every slice, so its map says nothing about a hidden one
        return side_view(self.fine, None, np.eye(4), self.grid)

    def coronal_view(self) -> SideView | None:
        if self.cross is None:
            return None
        _, _, labels, outline, matrix = self.cross
        return side_view(labels, outline, matrix, self.grid)

    def build(self, labels=None, outline=None, others=(), own_map=True) -> dict[str, TriangleMesh]:
        labels, outline = labels or self.labels, outline or self.outline
        view = self.model_view if own_map else None
        shaped = [v for v, k in self.names.items() if k.startswith(SHAPED) and v in self.wanted.values()]
        given = {}
        if view is not None:
            as_is = [v for v in shaped if self.names[v].startswith(AS_IS)]
            given = {"model_view": view, "model_view_for": shaped, "model_view_as_is_for": as_is}
        # A half fills its gaps with the reach the whole chose (modeler/holdout.py). With other series the
        # stage must test for itself, or it does not use them.
        reaches = self.reaches if self.phase is not None and not others else None
        full = interpolate_labels(
            labels, target_spacing_mm=FILL_MM, outline=outline, others=others, reaches=reaches, **given
        )
        self.log["reaches"] = {
            s.label: s.reach_intervals for s in full.record.structures if s.reach_intervals is not None
        }
        if others:
            self.log["helped"] = [self.names[s.label] for s in full.record.structures if s.other_series]
        show = table(v for v in np.unique(labels.data) if v)
        made = build_meshes(labels, show, DisplayParameters(), filled=full.volume, outline=full.outline).meshes
        return {k: made[f"s{v}"].display for k, v in self.wanted.items() if f"s{v}" in made}

    @cached_property
    def reference(self) -> dict[str, TriangleMesh]:
        out = self.build()
        if self.reaches is None:
            self.reaches = self.log["reaches"]
        return out

    def half(self, phase: int) -> Subject:
        """Every second slice, beginning with ``phase``. The gaps are filled as the whole was."""
        assert self.reference and self.phase is None
        return replace(
            self,
            image=every_second(self.image, phase),
            drawn=every_second(self.drawn, phase),
            labels=every_second(self.labels, phase),
            outline=every_second(self.outline, phase),
            fine=None,
            reaches=self.reaches,
            phase=phase,
            log={},
        )


def kept(names: dict[int, str]) -> set[int]:
    """Labels whose outline a run leaves as the spine model drew it (prepare/refine.left_as_drawn)."""
    return {v for v, k in names.items() if group(k) in ("discs", "canal")}


def refined(image: Volume, labels: Volume, keep, balance: float | None = None):
    p = None if balance is None else RefineParameters(balance=balance)
    done = refine_labels(image, labels, MODEL_MM, p, keep=keep)
    return done.labels, done.outline


def carried(labels: Volume, matrix: np.ndarray, grid: Volume) -> np.ndarray:
    """Where the labels lie on the grid of a series that ``matrix`` leads to: nearest voxel."""
    to = np.linalg.inv(labels.affine) @ np.linalg.inv(matrix) @ grid.affine
    at = np.stack(np.meshgrid(*map(np.arange, grid.shape), indexing="ij"), -1) @ to[:3, :3].T + to[:3, 3]
    at = np.rint(at).astype(int)
    ok = np.all((at >= 0) & (at < labels.shape), axis=-1)
    out = np.zeros(grid.shape, bool)
    out[ok] = labels.data[tuple(at[ok].T)] > 0
    return out


def open_subject(root: Path, case: str, start: str) -> tuple[Subject, dict]:
    """The subject and the judging series, ``slot: (image, LPS here to LPS there, thickness)``."""
    here = root / case
    image = read_image(here / "sag/image.nii.gz")
    drawn, names = read_labels(here / "sag" / start)
    fine = None
    if start == "spine":
        fine = load_nifti(here / "sag/spine/spine-1mm.nii.gz")
        number = {k: v for v, k in names.items()}
        data = np.where(fine.data > 0, fine.data.astype(np.int32) + 100, 0)
        data[data == number.get(CORD, -1)] = number.get(CANAL, 0)
        fine = fine.with_data(data.astype(np.uint8))
    labels, outline = refined(image, drawn, kept(names))
    subject = Subject(case, start, image, drawn, names, fine, labels, outline)
    said = {}

    def laid_over(name, first=image, where=drawn.data > 0, note=""):
        other = read_image(here / name / "image.nii.gz")
        found = register(first, other, where)
        said[name + note] = {
            "accepted": bool(found.accepted), "disagreement_mm": round(float(found.disagreement_mm), 3),
            "shift_mm": round(float(found.shift_mm), 2), "turn_deg": round(float(found.turn_deg), 2),
        }  # fmt: skip
        return other, found.matrix if found.accepted else None

    other, matrix = laid_over("cor")
    if matrix is not None:
        there, their_names = read_labels(here / "cor" / start)
        subject.cross = (other, there, *refined(other, there, kept(their_names)), matrix)
    placed = {name: laid_over(name) for name in JUDGES.values()}
    # T1 and the real T2 were taken with the same planes. One that is refused goes by way of the other.
    for name, by in (("t1", "t2"), ("t2", "t1")):
        middle, matrix = placed[by]
        if matrix is None:
            continue
        way = laid_over(name, middle, carried(drawn, matrix, middle), " by way of " + by)[1]
        if way is None:
            continue
        chain = way @ matrix
        if placed[name][1] is None:
            placed[name] = placed[name][0], chain
        else:
            at = image.index_to_patient(np.argwhere(drawn.data > 0)[::1000])
            gap = np.linalg.norm(moved(chain, at) - moved(placed[name][1], at), axis=1).mean()
            said[name]["direct_against_chain_mm"] = round(float(gap), 3)
    series = {"home": (image, np.eye(4), AXIAL_THICKNESS_MM)}
    for slot, name in JUDGES.items():
        other, matrix = placed[name]
        if matrix is not None:
            series[slot] = (other, matrix, AXIAL_THICKNESS_MM if slot == "ax1" else float(other.spacing[2]))
    subject.log["series"] = said
    return subject, series
