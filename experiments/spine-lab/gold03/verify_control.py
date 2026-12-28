"""Reproduce the paired scores from the saved NIfTI grids and linked Blender files."""

import sys
from pathlib import Path

import numpy as np
from compare_signal import document, load_nifti, put, sealed


def verify(old, new, control):
    rec = document(new / "control.json")
    folders = (old, new, control)
    runs = []
    for root in folders:
        run = document(root / "results.json")
        report = document(root / "reopened.json")
        diff = document(root / "residuals.json")
        if (
            report["results"] != sealed(root / "results.json")
            or diff["results"] != report["results"]
            or report["hash"] != sealed(root / "scanner.blend")
            or not report["unchanged_world"]
            or report["paired"] != report["cards"]
        ):
            raise ValueError("Unchecked Blender export")
        runs.append((run, diff))
    if (
        rec["inputs"] != [sealed(f / "results.json") for f in (old, new)]
        or runs[2][0]["control"]["parent_results"] != rec["inputs"][0]
        or runs[1][0]["geometry"] != runs[2][0]["geometry"]
    ):
        raise ValueError("Unpaired control")
    total = np.zeros(4)
    count = 0
    for k, entry in rec["series"].items():
        masks = []
        diffs = []
        reference = None
        for root, (run, diff) in zip(folders, runs, strict=True):
            name = k + "-support.nii.gz"
            f = root / "grids" / name
            g = root / "residuals" / (k + "-difference.nii.gz")
            if (
                sealed(f) != run["series"][k]["grids"][name]
                or sealed(g) != diff["series"][k]["digest"]
            ):
                raise ValueError("Changed grid")
            for path, items in ((f, masks), (g, diffs)):
                vol = load_nifti(path)
                if reference is None:
                    reference = vol.affine
                np.testing.assert_allclose(reference, vol.affine, rtol=0, atol=1e-5)
                items.append(vol.data[:, :, 1::2])
        np.testing.assert_array_equal(masks[1], masks[2])
        valid = (masks[0] == 1) & (masks[1] == 1)
        expected = entry["regions"]["all"]
        if (
            int(valid.sum()) != expected["n"]
            or int((masks[0] > masks[1]).sum()) != entry["lost"]
            or int((masks[1] > masks[0]).sum()) != entry["added"]
        ):
            raise ValueError("Different support")
        actual = np.array([np.abs(d[valid]).mean(dtype=float) for d in diffs])
        np.testing.assert_allclose(actual, np.array(expected["mae"])[[0, 2, 3]], rtol=0, atol=1e-7)
        count += expected["n"]
        total += np.array(expected["mae"]) * expected["n"]
    print(count, total / count)
    put(
        control / "verification.json",
        {
            "control": sealed(new / "control.json"),
            "columns": rec["columns"],
            "mae": (total / count).tolist(),
            "pixels": count,
            "saved_grid_columns": [0, 2, 3],
            "files": [
                {
                    p: sealed(root / p)
                    for p in (
                        "index.html",
                        "scanner.blend",
                        "reopened.json",
                        "residuals.json",
                        "results.json",
                    )
                }
                for root in folders
            ],
        },
    )


if __name__ == "__main__":
    verify(*map(Path, sys.argv[1:]))
