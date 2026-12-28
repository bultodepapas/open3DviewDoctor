"""Acquire a new, intensity-blind simulation from cached 3D material fractions."""

import argparse
from pathlib import Path

import numpy as np
from contrast import constants, magnitude
from scanner import LEVELS, byte, fractions, inputs, nifti, png, put, sealed

from trasluz.core.volume import Volume


def run(
    out, destination, series, te=None, tr=None, ti=None, centers=None, noise=0, bandwidth=1, seed=0
):
    plan, guide, geom = inputs(out)
    row = plan["stacks"][series].copy()
    if te is not None:
        row["te_ms"] = te
    if tr is not None:
        row["tr_ms"] = tr
    if ti is not None:
        row["inversion_ms"] = [ti] if ti else []
    coef = constants(row, LEVELS, centers)
    idx, x, valid, _, _ = fractions(out, guide, geom, series, row["shape"])
    planes = [c for c in guide["cards"] if c["series"] == series and c["slice"] == 1]
    (first,) = planes
    # Use the GOLD LPS frame so a new pulse never needs the source MR volumes.
    data = np.zeros(row["shape"], "f")
    data[idx] = x @ coef
    mask = np.zeros_like(data, "u1")
    mask[idx] = valid
    destination.mkdir(mode=0o700)
    hashes = {}
    for i in range(data.shape[2]):
        image = magnitude(data[:, :, i], row["spacing"], noise, bandwidth, seed + i)
        data[:, :, i] = image
        name = f"pulse-{i + 1}.png"
        hashes[name] = png(destination / name, byte(image))
    for name, array in (("magnitude", data), ("support", mask)):
        hashes[name + ".nii.gz"] = nifti(destination, name, Volume(array, first["matrix"]))
    put(
        destination / "pulse.json",
        {
            "geometry": sealed(out / "geometry.json"),
            "series": series,
            "sequence": row,
            "centers_ms": centers,
            "noise": noise,
            "bandwidth": bandwidth,
            "seed": seed,
            "weights": coef.tolist(),
            "frame": "GOLD LPS",
            "files": hashes,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("series")
    for k in ("te", "tr", "ti"):
        parser.add_argument("--" + k, type=float)
    parser.add_argument("--center", metavar="LEVEL=MS", action="append", default=[])
    parser.add_argument("--noise", type=float, default=0)
    parser.add_argument("--bandwidth", type=float, default=1)
    parser.add_argument("--seed", type=int, default=0)
    args = vars(parser.parse_args())
    overrides = {key: float(value) for key, value in (s.split("=") for s in args.pop("center"))}
    run(**args, centers=overrides)
