"""The files the modeller stage reads and writes."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator

from trasluz.core.hashing import HashMismatch, sha256_file
from trasluz.core.structures import State, Tier
from trasluz.mesh import TriangleMesh

CANDIDATE_NAME = "candidate.json"
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,79}")
_PART = re.compile(r"[a-z][a-z0-9_]{0,19}")

#: What the modeller says a part is. The checks decide what it counts as.
#: ``surface``: the structure's own surface. ``estimate``: the whole structure rebuilt from
#: features. ``bridge``: a piece that joins two measured pieces. ``ghost``: beyond the scan.
#: ``completion``: beyond the scan as well, with the form of a fitted reference shape.
#: ``inferred``: within the scan, where the outlines show nothing: added from a stated basis.
Role = Literal["surface", "estimate", "bridge", "ghost", "completion", "inferred"]
#: What a part counts as after the checks.
Decision = Literal["measured", "modelled", "illustration", "inferred", "rejected"]
#: What an inferred part rests on, the strongest first.
BasisKind = Literal["reference_shape", "symmetry", "neighbour", "drawn"]
MAIN = "main"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Step(_Model):
    """One thing that was done to a part, in order."""

    script: str = Field(description="Name of the library operation, or 'script' for free code.")
    sha256: str = Field(description="Of the operation's source file, or of the script itself.")
    parameters: dict[str, float | int | str | bool | None] = Field(default_factory=dict)


class Basis(_Model):
    """What an inferred part or a completion was taken from, and how well that lay on what the scan shows."""

    kind: BasisKind
    residual_mm: float | None = Field(
        default=None,
        ge=0,
        description="Mean distance between what the part was taken from and the outlines or the "
        "measured surface, once laid over it. None: nothing was laid over it ('drawn').",
    )
    from_structure: str | None = Field(
        default=None, description="Key of the structure it was brought over from ('neighbour')."
    )
    people: int | None = Field(default=None, description="In the reference shape.")
    source: str | None = Field(default=None, description="Of the reference shape.")
    licence: str | None = Field(default=None, description="Of the reference shape.")
    scale: float | None = Field(default=None, description="By how much it was made larger.")
    neighbour: Literal["above", "below"] | None = Field(
        default=None, description="Which of the two next structures it was brought over from."
    )
    agrees: dict[Literal["reference_shape", "symmetry", "above", "below"], float] = Field(
        default_factory=dict,
        description="Share of the part, in per cent, that each basis that could be asked would put "
        "there too. A basis that is not here could not be asked.",
    )

    @property
    def taken_from(self) -> str | None:
        """Its own name among those that can agree. None: 'drawn', which is none of them."""
        return {"neighbour": self.neighbour, "drawn": None}.get(self.kind, self.kind)


class HeldOut(_Model):
    """The hold-out test of the way a part was filled: mean errors at slices hidden from both."""

    error_mm: float
    pipeline_error_mm: float | None = None

    @property
    def as_good(self) -> bool:
        """Whether the way came at least as close to the hidden slices as the pipeline's own."""
        return self.pipeline_error_mm is not None and self.error_mm <= self.pipeline_error_mm


class Worker(_Model):
    """Which model worked, as a modeller or as an auditor. Never an address or a key."""

    provider: str = Field(description="Kind of provider, such as 'anthropic' or 'standin'.")
    model: str = Field(description="The name that was asked for.")
    reported_model: str | None = Field(
        default=None, description="The name the provider answered with. None: it gave none."
    )
    instructions_sha256: str | None = Field(default=None, description="Of the system prompt.")
    skills: dict[str, str] = Field(
        default_factory=dict, description="Skills it was given: name to sha256 of the text."
    )
    program_version: str

    def note_in(self, workers: list[Worker]) -> int:
        """Its position in the list, added if it is new. Only more skills make nobody new."""
        for n, w in enumerate(workers):
            if w.model_copy(update={"skills": self.skills}) == self:
                workers[n] = w.model_copy(update={"skills": w.skills | self.skills})
                return n
        workers.append(self)
        return len(workers) - 1


class CandidatePart(_Model):
    key: str = Field(description="Structure key of the run.")
    part: str = MAIN
    role: Role = "surface"
    file: str
    sha256: str
    history: list[Step] = Field(default_factory=list)
    held_out: HeldOut | None = Field(default=None, description="Of its way to fill the gaps, if tested.")
    reference: dict[str, str | int | None] | None = Field(
        default=None, description="Source and licence of the reference shape, if one was used."
    )
    basis: Basis | None = Field(default=None, description="Of an inferred part or a completion, and only of those.")

    @field_validator("key")
    @classmethod
    def _safe_key(cls, value: str) -> str:
        if not _KEY.fullmatch(value):
            raise ValueError("not a structure key")
        return value

    @field_validator("part")
    @classmethod
    def _safe_part(cls, value: str) -> str:
        if not _PART.fullmatch(value):
            raise ValueError("a part name is a-z, 0-9 and '_', at most 20 characters")
        return value

    @field_validator("file")
    @classmethod
    def _inside(cls, value: str) -> str:
        if value.startswith("/") or ".." in value.split("/") or "\\" in value:
            raise ValueError("a file lies inside the candidate folder")
        return value


class CandidateManifest(_Model):
    schema_version: str = "0.1"
    frame: Literal["LPS mm"] = "LPS mm"
    made_by: str = Field(default="unknown", max_length=120, description="Label of the modeller.")
    model_sha256: str | None = Field(
        default=None, description="Of the measured model.glb the work started from."
    )
    parts: list[CandidatePart]
    modellers: list[Worker] = Field(default_factory=list, description="Empty: not known.")
    steps: int | None = Field(default=None, description="Results that were judged on the way.")
    steps_kept: int | None = None
    submission: int | None = Field(default=None, description="Of this workspace, from 1 on.")

    def save(self, folder: str | Path) -> None:
        path = Path(folder) / CANDIDATE_NAME
        path.write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, folder: str | Path) -> CandidateManifest:
        text = (Path(folder) / CANDIDATE_NAME).read_text(encoding="utf-8")
        return cls.model_validate_json(text)


class PartVerdict(_Model):
    key: str
    part: str
    role: Role
    decision: Decision
    tier: Tier | None = Field(default=None, description="None when the part is rejected.")
    state: State | None = None
    modelled_by_ai: bool = Field(
        default=False, description="The part is not confirmed as measured and carries the mark."
    )
    unchanged: bool = Field(default=False, description="The mesh is the measured one.")
    reasons: list[str] = Field(default_factory=list, description="Codes; see rules.py.")
    cautions: list[str] = Field(default_factory=list, description="Codes that lower the state.")
    numbers: dict[str, float | int | bool | str | None] = Field(default_factory=dict)
    basis: Basis | None = Field(default=None, description="Of an inferred part or a completion.")


class Verdict(_Model):
    schema_version: str = "0.1"
    rules_version: str
    labels_sha256: str
    model_sha256: str | None
    parts: list[PartVerdict]
    limits: dict[str, dict[str, float]] = Field(default_factory=dict)

    def part(self, key: str, part: str = MAIN) -> PartVerdict:
        for p in self.parts:
            if (p.key, p.part) == (key, part):
                return p
        raise KeyError((key, part))


# -- meshes on disk ----------------------------------------------------------

#: A mesh from the sandbox is data from an untrusted program: refuse absurd sizes before reading.
MAX_POINTS, MAX_TRIANGLES = 4_000_000, 8_000_000
MAX_MESH_BYTES = 400_000_000


def write_mesh(mesh: TriangleMesh, path: str | Path) -> str:
    """Points as float64 LPS mm, triangles as int32. Returns the file's hash."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, points=mesh.points, triangles=mesh.triangles.astype(np.int32))
    return sha256_file(path)


def read_mesh(path: str | Path, sha256: str | None = None) -> TriangleMesh:
    """Read a mesh written by :func:`write_mesh` or by the workshop. Never runs what it reads."""
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{path.name}: not a plain file")
    if path.stat().st_size > MAX_MESH_BYTES:
        raise ValueError(f"{path.name}: the file is too large")
    if sha256 is not None and sha256_file(path) != sha256:
        raise HashMismatch(f"{path.name}: the content does not match the manifest")
    try:
        with zipfile.ZipFile(path) as z:  # a small file may unpack to a huge one
            if sum(i.file_size for i in z.infolist()) > MAX_MESH_BYTES:
                raise ValueError("too large")
        with np.load(path, allow_pickle=False) as data:
            points, triangles = data["points"], data["triangles"]
    except (OSError, KeyError, ValueError, EOFError, zipfile.BadZipFile) as error:
        raise ValueError(f"{path.name}: not a mesh file ({type(error).__name__})") from None
    if points.dtype.kind != "f" or triangles.dtype.kind not in "iu":
        raise ValueError(f"{path.name}: points must be floats and triangles integers")
    if len(points) > MAX_POINTS or len(triangles) > MAX_TRIANGLES:
        raise ValueError(f"{path.name}: the mesh is too large")
    return TriangleMesh(points, triangles)
