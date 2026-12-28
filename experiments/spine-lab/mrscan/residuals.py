"""Recheck every saved frame against the NIfTIs and export unclipped signed differences."""

import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scanner import byte, document, inputs, nifti, put, sealed

from trasluz.core.volume import load_nifti


def verify(path, expected):
    if sealed(path) != expected:
        raise ValueError("Digest mismatch")


def compare(out, volumes):
    plan, guide, _ = inputs(out)
    runs = document(out / "results.json")
    verify(out / "geometry.json", runs["geometry"])
    cards = {(c["series"], c["slice"]): i for i, c in enumerate(guide["cards"], 1)}
    dest = out / "residuals"
    dest.mkdir(mode=0o700)
    result = {}
    for key, row in runs["series"].items():
        source = volumes / (key + ".nii.gz")
        verify(source, plan["stacks"][key]["hash"])
        orig = load_nifti(source)
        data = {}
        for kind in ("synthetic", "support"):
            name = f"{key}-{kind}.nii.gz"
            p = out / "grids" / name
            verify(p, row["grids"][name])
            volume = load_nifti(p)
            np.testing.assert_allclose(volume.affine, orig.affine, atol=1e-5, rtol=0)
            if volume.shape != orig.shape:
                raise ValueError("Saved shape mismatch")
            data[kind] = volume.data
        scaled = orig.data / row["window"]
        mask = data["support"] == 1
        diff = np.where(mask, data["synthetic"] - scaled, 0)
        stats = []
        for n in range(1, orig.shape[2] + 1):
            k = n - 1
            imgs = {}
            for part in ("mr", "sim", "mask", "local"):
                name = f"{key}-{n}-{part}.png"
                path = out / "images" / name
                verify(path, row["frames"][str(n)]["files"][name])
                with Image.open(path) as im:
                    imgs[part] = np.asarray(im).swapaxes(0, 1)
            np.testing.assert_array_equal(imgs["mr"], byte(scaled[:, :, k]))
            np.testing.assert_array_equal(imgs["sim"][:, :, 2], imgs["local"])
            np.testing.assert_array_equal(imgs["local"], byte(data["synthetic"][:, :, k]))
            valid = mask[:, :, k]
            np.testing.assert_array_equal(imgs["mask"][:, :, 0] == 255, valid)
            error = diff[:, :, k][valid]
            stats.append(
                {
                    "slice": n,
                    "card": cards[key, n],
                    "evaluation": n % 2 == 0,
                    "valid": int(valid.sum()),
                    "mae": float(np.mean(abs(error), dtype=float)) if error.size else None,
                    "bias": float(np.mean(error, dtype=float)) if error.size else None,
                }
            )
        measured = abs(diff[:, :, 1::2][mask[:, :, 1::2]])
        expected = row["scores"]["all"]
        if len(measured) != expected["n"]:
            raise ValueError("Mask disagreement")
        np.testing.assert_allclose(
            measured.mean(dtype=float), expected["mae"][2], rtol=0, atol=1e-7
        )
        digest = nifti(dest, key + "-difference", orig.with_data(diff))
        result[key] = {"digest": digest, "planes": stats}
        print(key, len(stats), "planes aligned", flush=True)
    put(out / "residuals.json", {"results": sealed(out / "results.json"), "series": result})


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:]))
