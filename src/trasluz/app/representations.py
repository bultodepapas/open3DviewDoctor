"""Private, display-only Blender pairs, installed offline inside one exam."""

from __future__ import annotations

import re
from pathlib import Path

from trasluz.core.hashing import sha256_file

from .files import read_json

KEY = r"[a-z0-9-]{1,48}"
FOLDER = "representations"
FILES = ("preview.json.gz", "scene.blend")


def catalog(study: Path) -> dict:
    """Only the local installer can attach a pack. A copied folder is not a link."""
    root = study / FOLDER
    index = root / "index.json"
    if root.is_symlink() or index.is_symlink():
        return {}
    data = read_json(index)
    if not data or data.get("study") != study.name or data.get("format") != 1:
        return {}
    if not re.fullmatch("[0-9a-f]{64}", str(data.get("source", ""))):
        return {}
    entries = data.get("entries")
    if not isinstance(entries, dict):
        return {}
    valid = {}
    for key, item in entries.items():
        if not re.fullmatch(KEY, key) or not isinstance(item, dict):
            continue
        folder = root / key
        if (
            folder.is_symlink()
            or not isinstance(item.get("label"), str)
            or not re.fullmatch(r"[a-zA-Z0-9 .-]{1,64}", item["label"])
        ):
            continue
        if all(
            re.fullmatch("[0-9a-f]{64}", str(item.get(name, "")))
            and not (folder / name).is_symlink()
            and (folder / name).is_file()
            for name in FILES
        ):
            valid[key] = item
    return {"source": data["source"], "entries": valid}


def options(study: Path) -> list[dict]:
    return [
        {"key": key, "label": item["label"]}
        for key, item in catalog(study).get("entries", {}).items()
    ]


def checked(study: Path, key: str, name: str, source: str) -> Path | None:
    data = catalog(study)
    if data.get("source") != source or name not in FILES:
        return None
    item = data["entries"].get(key)
    if not item:
        return None
    path = study / FOLDER / key / name
    return path if sha256_file(path) == item[name] else None
