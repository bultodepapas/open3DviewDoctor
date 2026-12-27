"""From the classes a model reports to the structure table of this project."""

from __future__ import annotations

import colorsys
import hashlib
import json
from collections.abc import Iterable, Mapping
from functools import cache
from importlib import resources

from trasluz.core.structures import Side, Structure, StructureTable

_GROUP_HUE = {  # degrees on the colour wheel, saturation, lightness
    "bone": (42.0, 0.35, 0.80),
    "cartilage": (190.0, 0.30, 0.78),
    "disc": (200.0, 0.40, 0.65),
    "muscle": (8.0, 0.50, 0.52),
    "vessel": (350.0, 0.70, 0.48),
    "nerve": (52.0, 0.85, 0.58),
    "organ": (25.0, 0.55, 0.55),
}


@cache
def _resource() -> dict:
    text = resources.files("trasluz.segment").joinpath("resources/structure_names.json").read_text("utf-8")
    return json.loads(text)


def excluded_classes() -> frozenset[str]:
    """Classes that name a disease. Their voxels never leave the segmentation stage."""
    return frozenset(_resource()["excluded_classes"]["keys"])


def names_review_status() -> str:
    return _resource()["_review"]


def side_of(key: str) -> Side | None:
    """The patient's side from a class name: ``kidney_left``, ``rib_right_3``."""
    parts = key.split("_")
    if "left" in parts:
        return "left"
    if "right" in parts:
        return "right"
    return None


def colour_for(key: str, group: str | None) -> tuple[int, int, int]:
    """A colour that depends only on the key, so it is the same for every model and version.

    Left and right members of a pair share the colour: a colour must not be the only
    thing that tells the sides apart, and must not suggest a difference between them.
    """
    hue, sat, light = _GROUP_HUE.get(group or "", (0.0, 0.0, 0.70))
    base = "_".join(p for p in key.split("_") if p not in ("left", "right"))
    digest = hashlib.sha256(base.encode()).digest()
    spread = 60.0 if group == "organ" else 14.0
    hue += (digest[0] / 255.0 - 0.5) * 2 * spread
    light += (digest[1] / 255.0 - 0.5) * 0.16
    r, g, b = colorsys.hls_to_rgb((hue % 360.0) / 360.0, min(max(light, 0.0), 1.0), sat)
    return round(r * 255), round(g * 255), round(b * 255)


def unnamed_classes(keys: Iterable[str]) -> list[str]:
    """Classes without an authored name, for example after a model update."""
    names = _resource()["names"]
    return sorted(k for k in keys if k not in names and k not in excluded_classes())


def build_table(
    classes: Mapping[int, str], snomed: Mapping[str, str], model: str, labels: Iterable[int]
) -> StructureTable:
    """Rows for ``labels``, the integers present in one label map.

    ``classes`` and ``snomed`` come from the installed model, never from this package.
    A class without an authored name keeps its key as its name.
    """
    names = _resource()["names"]
    rows = []
    for label in sorted(labels):
        key = classes[label]
        if key in excluded_classes():
            raise ValueError("an excluded class reached the structure table")
        fallback = key.replace("_", " ")
        n = names.get(key, {})
        group = n.get("group")
        rows.append(
            Structure(
                label=label,
                key=key,
                snomed_code=snomed.get(key),
                clinical_name=n.get("clinical_name", fallback),
                name_en=n.get("name_en", fallback),
                name_es=n.get("name_es", fallback),
                side=side_of(key),
                group=group,
                colour=colour_for(key, group),
                model=model,
            )
        )
    return StructureTable(structures=rows)
