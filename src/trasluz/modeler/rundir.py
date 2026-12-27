"""Reading what a pipeline run left behind, one structure at a time."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import numpy as np

from trasluz.core.hashing import HashMismatch, sha256_file
from trasluz.core.report import FidelityReport, StructureReport
from trasluz.core.structures import State, Structure
from trasluz.core.volume import Volume, load_nifti
from trasluz.ingest.records import StudyRecord
from trasluz.mesh import MeshManifest, TriangleMesh, read_vtp
from trasluz.mesh.store import MANIFEST_NAME
from trasluz.mesh.voxelise import revoxelise
from trasluz.prepare import InterpolationRecord
from trasluz.prepare.holdout import USUAL_REACH
from trasluz.run import GLB_NAME, REPORT_NAME
from trasluz.verify.roundtrip import label_boxes

from .evidence import Evidence
from .measures import Numbers, surface_numbers


@dataclass
class RunFolder:
    """The measured side of every comparison. Only reads."""

    path: Path
    _evidence: dict[str, Evidence] = field(default_factory=dict)
    _numbers: dict[str, Numbers] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.path = Path(self.path)
        for name in ("segment/labels.nii.gz", f"mesh/{MANIFEST_NAME}", REPORT_NAME):
            if not (self.path / name).is_file():
                raise FileNotFoundError(f"the run folder has no {name}")

    @cached_property
    def labels(self) -> Volume:
        return load_nifti(self.path / "segment/labels.nii.gz")

    @cached_property
    def labels_sha256(self) -> str:
        return sha256_file(self.path / "segment/labels.nii.gz")

    @cached_property
    def report(self) -> FidelityReport:
        return FidelityReport.load(self.path / REPORT_NAME)

    @cached_property
    def manifest(self) -> MeshManifest:
        text = (self.path / "mesh" / MANIFEST_NAME).read_text(encoding="utf-8")
        found = MeshManifest.model_validate_json(text)
        if found.labels_sha256 not in (None, self.labels_sha256):
            raise HashMismatch("the surfaces were made from another label map")
        return found

    @cached_property
    def model_sha256(self) -> str | None:
        path = self.path / GLB_NAME
        return sha256_file(path) if path.is_file() else None

    @property
    def model_resolution_mm(self) -> float | None:
        value = self.manifest.display_parameters.get("model_resolution_mm")
        return None if value is None else float(value)

    @cached_property
    def slice_axis(self) -> int:
        """The axis with the thickest voxels; the last one when they are cubes."""
        spacing = np.array(self.labels.spacing)
        near = np.flatnonzero(spacing > 0.99 * spacing.max())
        return int(near[-1])

    @cached_property
    def _boxes(self) -> dict[int, tuple[slice, ...]]:
        return label_boxes(self.labels)

    def shown(self) -> list[str]:
        """Structures that have a surface and may be shown."""
        built = {m.structure.key for m in self.manifest.meshes}
        return [
            s.key
            for s in self.report.structures
            if s.key in built and s.state is not State.NOT_RELIABLE
        ]

    def said(self, key: str) -> StructureReport:
        return self.report.structure(key)

    def structure(self, key: str) -> Structure:
        return self._entry(key).structure

    def _entry(self, key: str):
        for m in self.manifest.meshes:
            if m.structure.key == key:
                return m
        raise KeyError(key)

    def filled(self, key: str) -> bool:
        return self._entry(key).filled_between_slices

    @cached_property
    def _reaches(self) -> dict[int, float]:
        path = self.path / "prepare/interpolation.json"
        if not path.is_file():
            return {}
        found = InterpolationRecord.load(path).structures
        # A record without the field is from before there was a choice.
        return {s.label: s.reach_intervals or USUAL_REACH for s in found}

    def reach(self, key: str) -> float | None:
        """How far outlines counted between slices, in slice intervals. None: nothing was filled."""
        return self._reaches.get(self.structure(key).label)

    def measured(self, key: str) -> TriangleMesh:
        """The pipeline's own surface, as it is shown."""
        entry = self._entry(key)
        path = self.path / "mesh" / entry.display_file
        if sha256_file(path) != entry.display_sha256:
            raise HashMismatch(f"{path.name}: the content does not match the manifest")
        return read_vtp(path)

    def evidence(self, key: str) -> Evidence:
        if key not in self._evidence:
            label = self.structure(key).label
            self._evidence[key] = Evidence.of(
                self.labels, label, self.slice_axis, self.model_resolution_mm, self._boxes.get(label)
            )
        return self._evidence[key]

    def numbers(self, key: str) -> Numbers:
        """What the checks say about the pipeline's own surface."""
        if key not in self._numbers:
            mesh = self.measured(key)
            self._numbers[key] = surface_numbers(
                mesh, self.evidence(key), mesh, self.model_resolution_mm
            )
        return self._numbers[key]

    def on_another(self, mesh: TriangleMesh, key: str) -> float:
        """The share of a mesh that lies on the one other structure it covers most.

        Looks at the whole label map; ``Evidence`` only knows the surroundings of its structure.
        """
        grid = self.labels
        index = grid.patient_to_index(mesh.points)
        low = np.maximum(np.floor(index.min(axis=0)).astype(int), 0)
        high = np.minimum(np.ceil(index.max(axis=0)).astype(int) + 1, grid.shape)
        if (high <= low).any():
            return 0.0
        affine = grid.affine.copy()
        affine[:3, 3] = grid.index_to_patient(low)
        part = grid.data[tuple(slice(a, b) for a, b in zip(low, high, strict=True))]
        held = part[revoxelise(mesh, Volume(part, affine))]
        size = np.bincount(held.astype(np.int64), minlength=self.structure(key).label + 1)
        size[[0, self.structure(key).label]] = 0
        return float(size.max()) / max(len(held), 1)

    def image(self) -> Volume | None:
        """The images the model was made from, as a second witness. None when they are not in the
        folder. A spine is often scanned twice on one grid: then the run says which was used."""
        chosen = self._chosen_volume()
        found = [chosen] if chosen else sorted((self.path / "ingest" / "volumes").glob("*.nii.gz"))
        fitting = [v for v in map(load_nifti, found) if v.same_grid(self.labels)]
        return fitting[0] if len(fitting) == 1 else None

    def _chosen_volume(self) -> Path | None:
        said, study = self.path / "run.json", self.path / "ingest" / "study.json"
        if not said.is_file() or not study.is_file():
            return None
        chosen = json.loads(said.read_text(encoding="utf-8")).get("stack_id")
        for _, stack in StudyRecord.load(study).stacks():
            if stack.stack_id == chosen and stack.volume_file:
                path = study.parent / stack.volume_file
                return path if path.is_file() else None
        return None
