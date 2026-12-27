"""A pipeline run on one SPIDER case, with the dataset's own outlines as the label map.

python spider_run.py <spider folder> <case> <series> <out folder>

The outlines of the thick series are given as labels, so that the comparison with the thin series is
about the space between the slices and not about segmentation. The levels are counted from the lowest
vertebra, as the dataset does; their names are only names.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "experiments" / "thick-slice")]
from common import load_mask, load_mha

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import save_nifti
from trasluz.run import run_study

NAMES = json.loads(
    (ROOT / "src/trasluz/segment/resources/structure_names.json").read_text(encoding="utf-8")
)["names"]
LEVELS = ("L5", "L4", "L3", "L2", "L1", "T12", "T11", "T10", "T9")
BONE, DISC = (226, 207, 170), (120, 160, 190)


def key_of(label: int) -> str | None:
    if 1 <= label <= len(LEVELS):
        return f"vertebrae_{LEVELS[label - 1]}"
    if label == 100:
        return "spinal_canal" if "spinal_canal" in NAMES else "spinal_cord"
    if 201 <= label < 201 + len(LEVELS):
        n = label - 201
        return f"intervertebral_disc_{LEVELS[n]}_{'S1' if n == 0 else LEVELS[n - 1]}"
    return None


def table_of(labels) -> StructureTable:
    rows = []
    for v in labels:
        key = key_of(v)
        if key not in NAMES:
            continue
        n = NAMES[key]
        rows.append(
            Structure(
                label=v, key=key, group=n["group"], clinical_name=n["clinical_name"],
                name_en=n["name_en"], name_es=n["name_es"], model="SPIDER outlines",
                colour=BONE if v < 100 else DISC,
            )
        )  # fmt: skip
    return StructureTable(structures=rows)


def main() -> None:
    root, case, series, out = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
    given = out / "given"
    given.mkdir(parents=True, exist_ok=True)
    image = load_mha(root / f"case-{case}/images/{case}_{series}.mha")
    mask = load_mask(root, case, series)
    table = table_of([int(v) for v in np.unique(mask.data) if v])
    known = [s.label for s in table.structures]
    mask = mask.with_data(np.where(np.isin(mask.data, known), mask.data, 0).astype(np.uint8))
    save_nifti(image.with_data(image.data.astype(np.float32)), given / "image.nii.gz")
    save_nifti(mask, given / "labels.nii.gz")
    (given / "structures.json").write_text(table.model_dump_json(), encoding="utf-8")
    result = run_study(
        given / "image.nii.gz", out / "run", labels_path=given / "labels.nii.gz",
        table_path=given / "structures.json",
    )  # fmt: skip
    print(result.status)


if __name__ == "__main__":
    main()
