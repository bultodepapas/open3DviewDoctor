"""The other series of an exam that the viewer may show beside the model, and where each one lies.

Only series that share the scanner's coordinates with the one the model was made from: without that,
one point in the patient has no place in them. Technical facts only, from the record of ingest.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from trasluz.core.run_folder import as_recorded, inside, read_json

FOLDER = "series"
_STACK = re.compile(r"[a-z0-9]{1,8}-\d{1,4}")
_OF_STACK = ("affine_lps", "shape", "slice_axis", "slice_spacing_mm", "slice_thickness_mm", "orientation")
_OF_SERIES = ("modality", "sequence", "reformat")


def series_beside(
    root: Path, record: dict[str, Any], volume: Path | None
) -> tuple[list[dict[str, Any]], dict[str, Path], int]:
    """The series of the model first, then the others; the files of the others by served name; and how
    many series are left out because their place is not known in the same coordinates.

    The scanner's coordinates are taken as they are. Where the run compared a series with that of the
    model and found it moved, ``moved_mm`` says by how much, and nothing is corrected.
    """
    stacks = [(s, k) for s in record.get("series", []) for k in s.get("stacks", [])]
    own = next(((s, k) for s, k in stacks if volume is not None and _file(root, k) == volume), None)
    if own is None or not own[1].get("affine_lps"):
        return [], {}, 0
    moved = {
        s.get("stack_id"): s.get("shift_mm")
        for s in (read_json(root, "fuse/fuse.json") or {}).get("series", [])
        if s.get("reason") == "ok"
    }
    found, files, elsewhere = [_said(*own) | {"file": None}], {}, 0
    for series, stack in stacks:
        name = stack.get("stack_id", "")
        path = _file(root, stack)
        if stack is own[1] or path is None or not stack.get("affine_lps"):
            continue
        # What was made for orientation only, and pictures of a screen, are not evidence of a shape.
        if series.get("localizer") or series.get("secondary_capture") or not _STACK.fullmatch(name):
            continue
        if not _same_place(own[0], series):
            elsewhere += 1
            continue
        if inside(root, path) is None or not as_recorded(root, path):
            continue
        served = f"{FOLDER}/{name}.nii.gz"
        files[served] = path
        found.append(_said(series, stack) | {"file": served, "moved_mm": moved.get(name)})
    return found, files, elsewhere


def _file(root: Path, stack: dict[str, Any]) -> Path | None:
    return root / "ingest" / stack["volume_file"] if stack.get("volume_file") else None


def _same_place(a: dict[str, Any], b: dict[str, Any]) -> bool:
    frame = a.get("frame_of_reference_index")
    return (
        frame is not None
        and frame == b.get("frame_of_reference_index")
        and a.get("study_index") == b.get("study_index")
    )


def _said(series: dict[str, Any], stack: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": stack.get("stack_id"),
        **{name: series.get(name) for name in _OF_SERIES},
        **{name: stack.get(name) for name in _OF_STACK},
    }


__all__ = ["FOLDER", "series_beside"]
