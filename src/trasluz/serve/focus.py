"""What an exam of the spine shows first: the spine in full, what is around it faintly.

A choice of display only. Every structure stays in the model, in the report and in the counts, and
the viewer and the pictures say that some are faint. The structures are chosen by rules from the
run's own records, never by a language model.
"""

from __future__ import annotations

from statistics import median
from typing import Any

_SPINE = ("vertebrae", "intervertebral_disc", "sacrum", "spinal_cord", "spinal_canal")
_SPINE_PARTS = ("spine", "sacrum")
#: A vertebra or disc that the edge of the scan cuts and that has less than this share of the
#: middle volume of its kind in the exam is mostly outside the scan.
MOSTLY_OUTSIDE = 0.5


def of_the_spine(key: str) -> bool:
    return key.startswith(_SPINE)


def is_spine_exam(study: dict[str, Any], run: dict[str, Any]) -> bool:
    """The coded body part of the primary series says spine. Where none is stated, the model for
    single vertebrae must have been used: it also runs where a spine is only part of the images."""
    stack = run.get("stack_id")
    for series in study.get("series", []):
        if stack and any(s.get("stack_id") == stack for s in series.get("stacks", [])):
            part = series.get("body_part")
            if series.get("spine") or (part or "").startswith(_SPINE_PARTS):
                return True
            if part:
                return False
    stages = (run.get("making") or {}).get("stages", [])
    return any(s.get("name") == "segment" and (s.get("settings") or {}).get("spine_model") for s in stages)


def around_the_spine(structures: list[dict[str, Any]]) -> list[str]:
    """The keys of the structures of a report that are drawn faintly in an exam of the spine. None
    if the report has no spine: then there is nothing to put first."""
    spine = [s for s in structures if of_the_spine(s["key"])]
    if not spine:
        return []
    sizes: dict[str, list[float]] = {}
    for s in spine:
        if s.get("volume_mm3"):
            sizes.setdefault(_kind(s["key"]), []).append(s["volume_mm3"])

    def mostly_outside(s: dict[str, Any]) -> bool:
        kin = sizes.get(_kind(s["key"]), [])
        size = s.get("volume_mm3")
        return bool(
            s.get("touches_scan_edge") and size and len(kin) > 2 and size < MOSTLY_OUTSIDE * median(kin)
        )

    return [s["key"] for s in structures if not of_the_spine(s["key"]) or mostly_outside(s)]


def _kind(key: str) -> str:
    return next(k for k in _SPINE if key.startswith(k))
