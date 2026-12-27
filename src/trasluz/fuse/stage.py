"""The fusion step of a run: from a study's record to what other series add, with a record on disk."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np

from trasluz.core.hashing import HashMismatch, sha256_file, write_sidecar
from trasluz.core.volume import Volume, load_nifti
from trasluz.ingest.records import StudyRecord
from trasluz.prepare import SideView, left_as_drawn
from trasluz.triage import TriageRecord

from .again import labels_made_before, note_code
from .companions import Companion, FuseRecord, choose_companions, choose_judge, side_views
from .register import register


def read_stack(study: StudyRecord, stack_id: str, ingest_dir: Path) -> Volume:
    _, stack = study.stack(stack_id)
    path = ingest_dir / stack.volume_file
    if stack.volume_sha256 and sha256_file(path) != stack.volume_sha256:
        raise HashMismatch(f"{path.name} changed after it was written")
    return load_nifti(path)


def fuse_study(
    study: StudyRecord,
    choice: TriageRecord,
    chosen: str,
    labels: Volume,
    out: Path,
    *,
    task: str,
    spacing_mm: float,
    model_mm: float | None,
    allow_preview: bool = True,
    made: dict | None = None,
    earlier_runs: Sequence[Path] = (),
) -> tuple[list[SideView], FuseRecord | None]:
    """``out``: the run folder. Each other series is segmented there by the same ``task``.

    ``made``: the provenance of ``labels``. With it, labels that a run in ``out`` or in
    ``earlier_runs`` made in the same way are used again. Without it every series is segmented.
    """
    names = choose_companions(study, choice, chosen)
    if not names:
        return [], None
    from trasluz.segment import segment  # imported late: needs the lab's settings

    companions, reused = [], set()
    for name in names:
        volume = read_stack(study, name, out / "ingest")
        path = out / "ingest" / study.stack(name)[1].volume_file
        folder = out / "fuse" / name
        before = labels_made_before(path, folder, made, earlier_runs)
        if before is not None:
            drawn, table = before
            reused.add(name)
        else:
            done = segment(path, folder, task, allow_preview=allow_preview)
            drawn, table = done.label_map, done.table
            note_code(folder)
        if not np.any(drawn.data):
            continue
        companions.append(Companion(name, volume, drawn, left_as_drawn(table)))
    image = read_stack(study, chosen, out / "ingest")
    views, record = side_views(image, labels, companions, spacing_mm, model_mm)
    series = [s.model_copy(update={"labels_from_before": s.stack_id in reused}) for s in record.series]
    record = record.model_copy(update={"series": series})
    path = out / "fuse" / "fuse.json"
    path.write_text(record.model_dump_json(indent=2) + "\n", encoding="utf-8")
    write_sidecar(path)
    return views, record


def judge_of(
    study: StudyRecord, choice: TriageRecord, chosen: str, labels: Volume, ingest_dir: Path
) -> tuple[Volume, np.ndarray] | None:
    """The second series in the same plane and where it lies, or None."""
    name = choose_judge(study, choice, chosen)
    if name is None:
        return None
    second = read_stack(study, name, ingest_dir)
    found = register(read_stack(study, chosen, ingest_dir), second, labels.data > 0)
    return (second, found.matrix) if found.accepted else None


__all__ = ["fuse_study", "judge_of", "read_stack"]
