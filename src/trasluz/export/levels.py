"""Levels of detail on disk: quantized GLB files and an index that a viewer reads first.

    levels.json           what each file holds, and how exact it is
    lod2.glb              the coarsest level: the whole model in one file
    lod1/<group>.glb      finer levels: one file per body system, fetched on demand
    lod0/<group>.glb

All files share one quantization grid, so structures from different files at the same
level still meet exactly.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.hashing import sha256_file
from trasluz.core.structures import State
from trasluz.mesh import Level

from .glb import GlbStructure, QuantizationGrid, write_glb

INDEX_NAME = "levels.json"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MeshError(_Model):
    """Distance between a mesh and the voxel boundary of its structure, in mm (gate 5)."""

    mean_mm: float
    p95_mm: float
    max_mm: float


class LevelStructure(_Model):
    n_triangles: int
    file: str
    error: MeshError | None = None
    max_from_display_mm: float = Field(description="Largest distance to the full display mesh.")


class LevelFile(_Model):
    file: str
    group: str | None = Field(description="Body system; None when the file holds the whole model.")
    bytes: int
    n_triangles: int
    sha256: str


class LevelEntry(_Model):
    name: str
    bound_mm: float = Field(description="Largest distance allowed to the full display mesh.")
    n_triangles: int
    bytes: int
    files: list[LevelFile]
    structures: dict[str, LevelStructure]


class LevelIndex(_Model):
    schema_version: str = "0.1"
    first: str = Field(description="The level to load first.")
    position_step_mm: float
    smoothing_bound_mm: float
    model_resolution_mm: float | None
    not_shown: list[str]
    levels: list[LevelEntry]


def write_levels(
    levels: Sequence[Level],
    items: Sequence[GlbStructure],
    folder: str | Path,
    *,
    errors: Mapping[str, Mapping[str, MeshError]] | None = None,
    smoothing_bound_mm: float,
    model_resolution_mm: float | None = None,
    asset_extras: dict | None = None,
) -> LevelIndex:
    """Write every level. ``items`` give tier, state and names; their meshes are not used.

    ``errors`` is ``{level name: {structure key: MeshError}}``. ``levels`` run from fine
    to coarse, as :func:`trasluz.mesh.build_levels` returns them.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    shown = [i for i in items if i.state is not State.NOT_RELIABLE]
    if not shown:
        raise ValueError("no structure can be shown, so there is nothing to export")
    grid = QuantizationGrid.around(
        level.meshes[i.structure.key].mesh for level in levels for i in shown
    )
    entries = []
    for level in levels:
        measured = (errors or {}).get(level.name, {})
        whole = level is levels[-1]
        groups: dict[str | None, list[GlbStructure]] = {}
        for item in shown:
            group = None if whole else item.structure.group or "other"
            groups.setdefault(group, []).append(
                _at_level(item, level, measured.get(item.structure.key))
            )
        files, structures = [], {}
        for group, members in groups.items():
            name = f"{level.name}.glb" if whole else f"{level.name}/{_file_name(group)}.glb"
            path = folder / name
            path.parent.mkdir(exist_ok=True)
            write_glb(
                members,
                path,
                grid=grid,
                asset_extras={
                    **(asset_extras or {}),
                    "level": level.name,
                    "level_bound_mm": level.bound_mm,
                    "smoothing_bound_mm": smoothing_bound_mm,
                    "group": group,
                },
            )
            files.append(
                LevelFile(
                    file=name,
                    group=group,
                    bytes=path.stat().st_size,
                    n_triangles=sum(len(m.mesh.triangles) for m in members),
                    sha256=sha256_file(path),
                )
            )
            for m in members:
                key = m.structure.key
                structures[key] = LevelStructure(
                    n_triangles=len(m.mesh.triangles),
                    file=name,
                    error=measured.get(key),
                    max_from_display_mm=level.meshes[key].max_from_display_mm,
                )
        entries.append(
            LevelEntry(
                name=level.name,
                bound_mm=level.bound_mm,
                n_triangles=sum(f.n_triangles for f in files),
                bytes=sum(f.bytes for f in files),
                files=files,
                structures=structures,
            )
        )
    index = LevelIndex(
        first=levels[-1].name,
        position_step_mm=grid.step_m * 1000,
        smoothing_bound_mm=smoothing_bound_mm,
        model_resolution_mm=model_resolution_mm,
        not_shown=[i.structure.key for i in items if i.state is State.NOT_RELIABLE],
        levels=entries,
    )
    (folder / INDEX_NAME).write_text(index.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return index


def _at_level(item: GlbStructure, level: Level, error: MeshError | None) -> GlbStructure:
    m = level.meshes[item.structure.key]
    facts = {
        **(item.mesh_facts or {}),
        "level": level.name,
        "level_bound_mm": level.bound_mm,
        "n_triangles": len(m.mesh.triangles),
        "max_from_display_mm": m.max_from_display_mm,
    }
    if error is not None:
        facts["from_voxel_boundary"] = error.model_dump()
    return replace(item, mesh=m.mesh, normals=m.normals, mesh_facts=facts)


def _file_name(group: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", group)
