"""Offline voxel comparison. Only synthetic examples belong in the repository."""

import base64
import json
import os
import sys
from pathlib import Path

import numpy as np
import ten_core
import ten_local
import ten_models
import ten_report
import ten_scenes
import ten_trial
from assess import private_output
from inputs import sealed
from reference import put

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import load_nifti

HERE = Path(__file__).resolve().parent
PAGE = HERE / "ten_view.html.in"


def start(stream, meta):
    before, after = PAGE.read_text().split("<!--VOLUMES-->")
    stream.write(before)
    return after.replace(
        "/*DATA*/", json.dumps(meta, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    )


def embed(stream, case, method, x):
    """16-bit display data, X fastest. Stream four planes at a time."""
    if not np.isfinite(x).all() or x.ndim != 3:
        raise ValueError("Expected a finite display volume")
    stream.write(f'<script type="application/octet-stream" id="vol-{case}-{method}">')
    # Encode each complete plane independently for random access at display time.
    for k in range(x.shape[2]):
        plane = np.rint(65535.0 * np.clip(x[:, :, k].T, 0.0, 1.0)).astype("<u2")
        stream.write(base64.b64encode(plane.tobytes()).decode("ascii"))
    stream.write("</script>\n")


def header(shape, spacing, keys, scores=None):
    return {
        "shape": list(map(int, shape)),
        "spacing": list(map(float, spacing)),
        "factor": ten_core.FACTOR,
        "names": ten_report.NAMES,
        "notes": ten_report.NOTES,
        "cases": keys,
        "scores": scores,
    }


def gallery(stream):
    """Exactly one fixed test seed. Replay each displayed condition before rendering."""
    index = ten_trial.verify(ten_report.FOLDER)
    seed = ten_trial.TEST[0]
    names = {k: ten_report.CASES[k] for k in ten_scenes.CASES}
    for case in names:
        ref, others, truth, _ = ten_scenes.scene(seed, case)
        p = ten_core.prepare(ref, others)
        if case == ten_scenes.CASES[0]:
            meta = header(truth.shape, truth.spacing, names)
            meta["seed"] = seed
            end = start(stream, meta)
        if list(truth.shape) != meta["shape"] or not np.allclose(truth.spacing, meta["spacing"]):
            raise ValueError("Unmatched example grid")
        embed(stream, case, "truth", truth.data)
        for method in ten_models.METHODS:
            volume = np.moveaxis(ten_models.estimate(p, method), 0, -1)
            diff = abs(volume - truth.data)
            error = diff[:, :, np.arange(volume.shape[2]) % 3 != 0].mean()
            if not np.isclose(
                error, float(index[seed, case, method]["inserted"]), atol=2e-7, rtol=1e-5
            ):
                raise ValueError("Different synthetic reconstruction")
            embed(stream, case, method, volume)
    stream.write(end)


def private(folder):
    private_output(folder)
    data = ten_local.check(folder)
    output = folder / "compare.html"
    template = sha256_file(PAGE)
    code = sha256_file(Path(__file__))
    lo, hi = data["window"]
    if not hi > lo:
        raise ValueError("Invalid display normalization")
    with output.open("x") as stream:
        for key in ten_models.METHODS:
            volume = load_nifti(folder / (key + ".nii.gz"))
            if key == "linear":
                shape = volume.shape
                affine = volume.affine
                end = start(
                    stream, header(shape, volume.spacing, {"local": "Local study"}, data["scores"])
                )
            if volume.shape != shape or not np.allclose(volume.affine, affine):
                raise ValueError("Different grid")
            embed(stream, "local", key, (volume.data - lo) / (hi - lo))
            del volume
        stream.write(end)
    if (
        data != ten_local.check(folder)
        or template != sha256_file(PAGE)
        or code != sha256_file(Path(__file__))
    ):
        raise ValueError("Changed comparison")
    put(
        folder / "viewer.json",
        {
            "code": code,
            "template": template,
            "page": write_sidecar(output),
            "inputs": sealed(folder / "experiment.json"),
            "labels": sha256_file(HERE / "ten_report.py"),
        },
    )
    print("Checked local viewer")


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 1:
        with (ten_report.FOLDER / "explorer.html").open("w") as stream:
            gallery(stream)
    elif len(sys.argv) == 2:
        private(Path(sys.argv[1]))
    else:
        raise SystemExit("Pass one private experiment folder or no argument for synthetic examples")
