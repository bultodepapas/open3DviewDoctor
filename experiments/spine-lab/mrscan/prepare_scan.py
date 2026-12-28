"""Bind a sealed GOLD comparison to the separate V4 enhanced-frame audit."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gold"))
from reference import FIT, TEST, document, load_views, put, sealed
from seal_gold import check

# isort: split
from canonical import copy_checked


def timing(row, view):
    grid = view.image
    if (
        view.axis != 2
        or not row["accepted"]
        or tuple(row["shape"]) != grid.shape
        or not np.allclose(grid.spacing, row["spacing"], rtol=0, atol=2e-5)
        or not np.allclose(grid.direction, row["direction"], rtol=0, atol=2e-5)
        or not np.isclose(view.thickness, row["thickness_mm"])
        or not 0 <= row["max_pixel_disagreement"] <= 0.01
        or not 0 <= row["max_corner_origin_mm"] <= 0.01
        or len(set(row["frames"])) != grid.shape[2]
    ):
        raise ValueError("Acquisition audit mismatch")
    return {
        k: row[k]
        for k in ("tr_ms", "te_ms", "inversion_ms", "field_T", "thickness_mm", "spacing", "shape")
    }


def stage(gold, volumes, audit, base, axial, out):
    check(gold)
    edition = document(gold / "gold.json")["edition"]
    if edition not in ("GOLD 02", "GOLD 03"):
        raise ValueError("Expected GOLD 02 or 03")
    acquisition = document(audit)
    bound = {}
    for k, (view, _) in load_views(gold, volumes, FIT + TEST).items():
        folder = axial if k.startswith("fit") else base
        name = k + ".nii.gz"
        digest = sealed(volumes / name)
        if json.loads((folder / "registration.json").read_text())["inputs"][name] != digest:
            raise ValueError("Wrong audited input")
        row = timing(acquisition[k], view)
        if bool(row["inversion_ms"]) != (k == "stir"):
            raise ValueError("Unexpected inversion timing")
        bound[k] = dict(row, hash=digest)
    if out.is_symlink() or out.resolve() == gold.resolve():
        raise ValueError("Use a new private folder")
    out.mkdir(exist_ok=True, mode=0o700)
    files = {name: copy_checked(gold / name, out / name) for name in ["gold.blend", "guide.json"]}
    put(
        out / "scan.json",
        {
            "edition": edition,
            "release": sealed(gold / "release.json"),
            "audit": sealed(audit),
            "files": files,
            "stacks": bound,
        },
    )


if __name__ == "__main__":
    stage(*map(Path, sys.argv[1:]))
