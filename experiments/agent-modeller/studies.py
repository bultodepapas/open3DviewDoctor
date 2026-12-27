"""Simulated thick-slice studies from public thin labels, as a workspace for the agent's tools.

python studies.py <spider folder> <pancreas-ct folder> <work folder> [--set dev|held]

Writes ``<work>/truth/<name>.nii.gz`` (the thin labels, which no tool reads), ``<work>/inputs`` and
``<work>/space`` (a tool workspace with one finished run per study). Each study is a stack in which
only every n-th thin slice is left, so its outlines are perfect and the gaps are the only error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "thick-slice"))
from common import crop, load_mask, slices_last, thicken

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume, load_nifti, save_nifti
from trasluz.tools import Policy, Registry, StudyEntry, Workspace, WorkspaceConfig
from trasluz.tools.admin import save_config

SETS = {
    "dev": {"spine": (142, 162, 209), "abdomen": (2, 3, 4)},
    "held": {"spine": (5, 7, 11, 18, 22), "abdomen": (5, 6, 7, 8, 9)},
}
STEP = {"spine": 5, "abdomen": 5}  # about 4.5 mm and 5 mm between the slices that are left
PHASE = 2
ORGANS = {
    1: ("spleen", None), 3: ("kidney_left", "left"), 4: ("gallbladder", None),
    5: ("esophagus", None), 6: ("liver", None), 7: ("stomach", None), 11: ("pancreas", None),
    14: ("duodenum", None),
}  # fmt: skip
LEVELS = ["L5", "L4", "L3", "L2", "L1", "T12", "T11", "T10", "T9", "T8"]


def structure(label: int, region: str) -> Structure:
    side = None
    if region == "abdomen":
        key, side = ORGANS[label]
    elif label == 100:
        key = "spinal_canal"
    elif label > 200:
        key = f"disc_{label - 200}"
    else:
        key = f"vertebrae_{LEVELS[label - 1]}"
    name = key.replace("_", " ")
    return Structure(
        label=label, key=key, clinical_name=name, name_en=name, name_es=name, side=side,
        model="hand outlines",
    )  # fmt: skip


def group(key: str) -> str:
    """The class a structure is reported under."""
    if key.startswith("vertebrae"):
        return "vertebra"
    return "disc" if key.startswith("disc") else "canal" if key == "spinal_canal" else key


def thin_labels(roots: dict[str, Path], region: str, case: int) -> Volume:
    if region == "spine":
        return crop(load_mask(roots["spine"], case, "t2_SPACE"))
    labels = load_nifti(roots["abdomen"] / "labels-all" / f"label{case:04d}.nii.gz")
    data = np.where(np.isin(labels.data, list(ORGANS)), labels.data, 0).astype(np.uint8)
    # The box of the labels only: nothing outside it is used.
    where = np.argwhere(data)
    lo, hi = np.maximum(where.min(axis=0) - 14, 0), where.max(axis=0) + 15
    affine = labels.affine.copy()
    affine[:3, 3] = labels.index_to_patient(lo)
    part = data[tuple(slice(a, b) for a, b in zip(lo, hi, strict=True))]
    return slices_last(Volume(part, affine), 2)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spider", type=Path)
    p.add_argument("abdomen", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--set", choices=SETS, default="dev")
    a = p.parse_args()
    a.work = a.work.resolve()
    roots = {"spine": a.spider, "abdomen": a.abdomen}
    entries = []
    for folder in ("truth", "inputs", "space"):
        (a.work / folder).mkdir(parents=True, exist_ok=True)
    for region, cases in SETS[a.set].items():
        for case in cases:
            name = f"{region}-{case}"
            thin = thin_labels(roots, region, case)
            thick = thicken(thin, STEP[region], PHASE)
            values = [int(v) for v in np.unique(thick.data) if v]
            table = StructureTable(structures=[structure(v, region) for v in values])
            save_nifti(thin, a.work / "truth" / f"{name}.nii.gz")
            save_nifti(thick, a.work / "inputs" / f"{name}-labels.nii.gz")
            table.save(a.work / "inputs" / f"{name}-table.json")
            # There is no image: the stack holds the outlines drawn in one grey value.
            grey = thick.with_data((thick.data > 0).astype(np.int16) * 100)
            save_nifti(grey, a.work / "inputs" / f"{name}.nii.gz")
            entries.append(
                StudyEntry(
                    source=str(a.work / "inputs" / f"{name}.nii.gz"),
                    labels=str(a.work / "inputs" / f"{name}-labels.nii.gz"),
                    table=str(a.work / "inputs" / f"{name}-table.json"),
                    data_class="public",
                )
            )
    policy = Policy(
        data_level="L1",
        preapproved=tuple(Policy.model_fields["enabled"].default),
        max_calls=100_000,
        max_builds=1000,
    )
    save_config(a.work / "space", WorkspaceConfig(policy=policy, studies=entries))
    registry = Registry(Workspace(a.work / "space"), caller="set-up")
    done = {}
    for entry, s in zip(entries, registry.call("list_studies")["result"]["studies"], strict=True):
        answer = registry.call("build_model", {"study_id": s["study_id"]})["result"]
        run = registry.session.resolve("rp", answer["report_id"])
        out = a.work / "space" / "private" / "runs" / run / "out"
        for volume in (out / "ingest" / "volumes").glob("*"):
            volume.unlink()  # the grey stack is not an image, so no check may use it as one
        done[Path(entry.source).name.removesuffix(".nii.gz")] = run
        print(entry.source, answer["status"], flush=True)
    (a.work / "runs.json").write_text(json.dumps(done, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
