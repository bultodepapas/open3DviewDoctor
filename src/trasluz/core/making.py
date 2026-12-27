"""How a run was made: which program, from which images, with which settings, on what machine.

``trasluz.run`` writes a :class:`Making` into ``run.json``, however the run ends. It holds no
path, no host or user name, no date of the study and no free text taken from the images.

Two identifiers with different jobs:

- ``run_id`` is drawn at random when the run starts. It names this run and nothing else.
- ``recipe_sha256`` is a hash of everything here that shapes the result. Two runs with the same
  one were made the same way from the same images. When and on what machine a run was made, how
  long it took and its id are not part of it. What a stage decided while it ran is: which step of
  the segmentation had enough memory, how far each structure was filled between slices.
"""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .hashing import sha256_bytes

SCHEMA_VERSION = "0.1"
#: The file of a run folder that holds the record, and its key there.
RUN_NAME, MAKING_KEY = "run.json", "making"

Setting = str | int | float | bool | None | list[str] | list[int] | list[float]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Program(_Model):
    name: str = "trasluz"
    version: str
    revision: str = Field(
        default="unknown", description="Commit of the checkout it ran from; 'unknown' without one."
    )
    uncommitted_changes: bool | None = Field(
        default=None, description="In the program's own source folder. None: not known."
    )
    source_sha256: str = Field(
        description="Of the files of the program that shape a result, as they were when it ran."
    )
    libraries: dict[str, str] = Field(default_factory=dict, description="Name to version.")


class Images(_Model):
    """The stack the model was built from, as ingest recorded it."""

    modality: str
    series_sha256: str = Field(description="Hash over the sorted hashes of the series' files.")
    volume_sha256: str | None = Field(
        default=None, description="Of the volume that ingest wrote from them."
    )
    shape: tuple[int, int, int] | None = None
    voxel_size_mm: tuple[float, float, float] | None = None
    affine_lps: list[list[float]] | None = None


class StageMade(_Model):
    name: str
    settings: dict[str, Setting] = Field(
        default_factory=dict, description="What was set, and what the stage decided for the study."
    )
    structures: dict[str, dict[str, Setting]] = Field(
        default_factory=dict, description="The same, where it differs by structure. By key."
    )
    seconds: float | None = Field(
        default=None, description="None: its time is counted with the stage before it."
    )


class GateMade(_Model):
    gate: int = Field(ge=1, le=7)
    name: str
    ran: bool = Field(description="At least one of its checks gave an outcome.")
    checks: list[str] = Field(default_factory=list, description="Checks that gave an outcome.")
    checks_not_run: list[str] = Field(default_factory=list)
    limits: dict[str, Setting] = Field(default_factory=dict, description="Empty if it did not run.")


class Machine(_Model):
    """What the times were measured on. A class of machine, never which one."""

    cpu: str = "unknown"
    cores: int | None = None
    threads: int | None = Field(default=None, description="Most that the mesh stages may use.")
    memory_gb: float | None = Field(
        default=None, description="Installed, or what the container may use if that is less."
    )
    system: str = "unknown"
    gpu: str | None = Field(default=None, description="None: no GPU was used.")
    gpu_memory_mb: int | None = None
    gpu_driver: str | None = None


class Making(_Model):
    schema_version: str = SCHEMA_VERSION
    run_id: str = Field(default_factory=lambda: secrets.token_hex(8))
    recipe_sha256: str = ""
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    program: Program
    images: Images | None = Field(default=None, description="None: no stack was chosen.")
    stages: list[StageMade] = Field(default_factory=list, description="In the order they ran.")
    gates: list[GateMade] = Field(default_factory=list)
    machine: Machine = Field(default_factory=Machine)

    def shapes_the_result(self) -> dict:
        """The part of the record that ``recipe_sha256`` covers.

        The commit is left out: ``source_sha256`` says which code ran, also where a commit is not
        known or not the whole truth, and it does not change with a commit that touches documents.
        """
        said = self.model_dump(mode="json", include={"program", "images", "stages", "gates"})
        for name in ("revision", "uncommitted_changes"):
            del said["program"][name]
        for stage in said["stages"]:
            del stage["seconds"]
        return said

    def recipe(self) -> str:
        text = json.dumps(self.shapes_the_result(), sort_keys=True, ensure_ascii=False)
        return sha256_bytes(text.encode())

    def sealed(self) -> Making:
        return self.model_copy(update={"recipe_sha256": self.recipe()})

    @classmethod
    def of_run(cls, folder: str | Path) -> Making | None:
        """The record of a run folder. None: the run is from before this was recorded."""
        run = json.loads((Path(folder) / RUN_NAME).read_text(encoding="utf-8"))
        found = run.get(MAKING_KEY)
        return None if found is None else cls.model_validate(found)
