"""Which reference shape belongs to a structure, and where the shapes are kept.

A shape is a file ``NAME.npz`` with its record ``NAME.json`` (source, licence, how many people) in the
folder that ``TRASLUZ_REFERENCE_SHAPES`` names. It is not part of the repository: it is built from a
public dataset by ``experiments/agent-modeller/shapes.py``. Without the folder nothing is missing but
the operations that need a reference, which then say so.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

FOLDER = "TRASLUZ_REFERENCE_SHAPES"
#: Structure keys to the name of a shape. The shape has no side, no level and no person.
KINDS = ((re.compile(r"vertebrae_L[1-5]"), "lumbar"),)

#: Vertebrae of one kind, from the top. The first two of the neck and the sacrum are like no other.
ROWS = tuple(
    [f"vertebrae_{letter}{n}" for n in range(first, last + 1)]
    for letter, first, last in (("C", 3, 7), ("T", 1, 12), ("L", 1, 5))
)


def neighbours(key: str, shown: list[str]) -> dict[str, str]:
    """The next structure of the same kind on either side, among those the model shows."""
    row = next((r for r in ROWS if key in r), [])
    at = row.index(key) if row else 0
    found = {"above": row[at - 1] if at else None, "below": (row + [None])[at + 1] if row else None}
    return {which: other for which, other in found.items() if other in shown}


def shape_for(key: str) -> Path | None:
    """The file for this structure; None if there is no shape of its kind, or no folder."""
    folder = os.environ.get(FOLDER)
    name = next((n for pattern, n in KINDS if pattern.fullmatch(key)), None)
    if not folder or name is None:
        return None
    path = Path(folder) / f"{name}.npz"
    return path if path.is_file() and path.with_suffix(".json").is_file() else None


def source_of(key: str) -> dict | None:
    """What the shape was made from, for the record of a model that used it."""
    path = shape_for(key)
    if path is None:
        return None
    said = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    return {k: said.get(k) for k in ("name", "source", "licence", "people", "shapes")}
