"""Portable modelling plans. Only the typed reconstruction settings reach the pipeline."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .hashing import sha256_bytes

Pass = Literal["refine", "fusion", "prediction", "surface"]
ORDER: tuple[Pass, ...] = ("refine", "fusion", "prediction", "surface")


class Reconstruction(BaseModel):
    """Optional work in engine order. Checks, measured slices and export are never optional."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    passes: tuple[Pass, ...]
    iterations: int = Field(strict=True, ge=1, le=150)
    outline_iterations: int = Field(strict=True, ge=1, le=60)

    @model_validator(mode="after")
    def valid_order(self) -> Self:
        if (
            self.passes != tuple(p for p in ORDER if p in self.passes)
            or "surface" not in self.passes
        ):
            raise ValueError("expected unique passes in engine order ending in surface")
        if len(self.passes) > 1 and self.passes[0] != "refine":
            raise ValueError("additional views need a refined outline")
        return self


STANDARD = Reconstruction(passes=ORDER, iterations=150, outline_iterations=60)


class Words(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    en: str = Field(min_length=1, max_length=300)
    es: str = Field(min_length=1, max_length=300)

    @field_validator("en", "es")
    @classmethod
    def plain(cls, value: str) -> str:
        if not value.isprintable() or not value.strip():
            raise ValueError("expected plain text")
        return value.strip()


class Studio(BaseModel):
    """Tools reusable on a new model without copying any study-specific geometry."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    layout: Literal["parts", "groups", "state"] = "groups"
    material: Literal["atlas", "clay", "glass"] = "atlas"
    views: tuple[Literal["anterior", "posterior", "left", "right", "superior", "inferior"], ...] = (
        Field(default=("anterior", "left"), min_length=1, max_length=6)
    )
    frame_percent: int = Field(default=122, strict=True, ge=105, le=180)
    slices: int = Field(default=1, strict=True, ge=0, le=3)
    looks: tuple[
        Literal["atlas", "crystal", "through", "cutaway", "apart", "levels", "layers", "clay"], ...
    ] = Field(default=(), max_length=3)

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if len(set(self.views)) != len(self.views) or len(set(self.looks)) != len(self.looks):
            raise ValueError("duplicate studio pass")
        return self


DEFAULT_STUDIO = Studio()


class Recipe(BaseModel):
    """Private metadata and optional, human-reviewed directions for work on a copy."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    format: Literal["trasluz.recipe/1"]
    name: Words
    version: str = Field(pattern=r"^[0-9]+(\.[0-9]+){0,2}$", max_length=16)
    reconstruction: Reconstruction
    blender: Studio = DEFAULT_STUDIO
    instructions: tuple[Words, ...] = Field(max_length=10)

    @field_validator("name")
    @classmethod
    def short(cls, value: Words) -> Words:
        if max(len(value.en), len(value.es)) > 56:
            raise ValueError("name too long")
        return value

    @property
    def id(self) -> str:
        return sha256_bytes(self.model_dump_json().encode())
