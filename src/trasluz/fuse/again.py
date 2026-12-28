"""Labels of another series that an earlier run made already.

A run segments every other series it uses, and that is most of the time fusion takes. The images of a
study do not change between its runs, so the labels can be taken from an earlier one. Only when nothing
that shapes them has changed: the same images, the same task, the same weights, versions and way of
handing over the images as the run used for its chosen series a moment ago, and the same code of the
segmentation stage. Anything missing or different means that the series is segmented again.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterable
from functools import cache
from pathlib import Path

from trasluz.core.hashing import (
    HashMismatch,
    sha256_bytes,
    sha256_file,
    sidecar_path,
    verify_sidecar,
    write_sidecar,
)
from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume, load_nifti

FILES = ("labels.nii.gz", "structures.json", "provenance.json")
#: Beside the labels: the code that made them.
CODE = "segment-code.txt"


@cache
def segment_code() -> str:
    """Read once per process, like the record of the program: files may change on disk meanwhile."""
    import trasluz.segment as stage

    root = Path(stage.__file__).parent
    files = sorted(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    return sha256_bytes("\n".join(f"{p.relative_to(root)} {sha256_file(p)}" for p in files).encode())


def note_code(folder: Path) -> None:
    (folder / CODE).write_text(segment_code() + "\n", encoding="ascii")
    write_sidecar(folder / CODE)


def _models(said: dict) -> tuple:
    """What must be equal between two provenance records for their labels to be made alike."""
    spine = said.get("spine_model") or {}
    return tuple(
        json.dumps(v, sort_keys=True)
        for v in (
            said.get("task"),
            said.get("preview"),
            said.get("pipeline_version"),
            said.get("versions"),
            said.get("weights_sha256"),
            # The rule, not what it came to: that depends on the slices of each series.
            said.get("handed_over_rule"),
            spine.get("used"),
            spine.get("weights_sha256"),
        )
    )


def _fits(folder: Path, image_sha256: str, now: dict) -> bool:
    try:
        for name in (*FILES, CODE):
            verify_sidecar(folder / name)
        said = json.loads((folder / "provenance.json").read_text(encoding="utf-8"))
        code = (folder / CODE).read_text(encoding="ascii").strip()
    except (OSError, ValueError, HashMismatch):
        return False
    alike = bool(now.get("weights_sha256")) and _models(said) == _models(now)
    return alike and said.get("input_sha256") == image_sha256 and code == segment_code()


def labels_made_before(
    volume_path: Path, folder: Path, now: dict | None, earlier_runs: Iterable[Path] = ()
) -> tuple[Volume, StructureTable] | None:
    """The labels for ``volume_path``, put into ``folder``, or None when they must be made.

    ``now``: the provenance of the chosen series' labels in this run. ``earlier_runs``: run folders
    of the same study; the folder itself is looked at first.
    """
    if not now:
        return None
    image = sha256_file(volume_path)
    places = [folder] + [p for run in earlier_runs for p in sorted(Path(run).glob("fuse/*/"))]
    for place in places:
        if not _fits(place, image, now):
            continue
        if place.resolve() != folder.resolve():
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
            for name in (*FILES, CODE):
                for path in (place / name, sidecar_path(place / name)):
                    shutil.copyfile(path, folder / path.name)
        return load_nifti(folder / "labels.nii.gz"), StructureTable.load(folder / "structures.json")
    return None


__all__ = ["labels_made_before", "note_code", "segment_code"]
