"""Replay the separate mixture/tensor comparison locally on the frozen model-19 inputs."""

import argparse
import json
import os
from dataclasses import replace
from pathlib import Path

import fusion_build
import fusion_holdout
import numpy as np
import ten_blend
import ten_core
import ten_local
import ten_report
import ten_view
from assess import frozen, private_output
from elastic import Slab
from inputs import registered, sealed
from reference import put
from scipy.ndimage import gaussian_filter
from weave_build import KEYS, crop

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import load_nifti

METHODS = ("linear", *ten_blend.NAMES)
EXTRA = ("average", "adaptive")


def sources():
    folder = ten_report.FOLDER
    if ten_blend.report(folder / "blend.csv") != json.loads((folder / "blend.json").read_bytes()):
        raise ValueError("Unverified synthetic follow-up")
    files = (
        "ten_followup.py",
        "ten_report.py",
        "ten_view.html.in",
        "ten_view.py",
        "ten-results/blend.json",
    )
    return {**ten_blend.sources(), **{k: sha256_file(ten_report.HERE / k) for k in files}}


def audit(roi, thickness, views):
    ref, hidden, lo, hi = fusion_holdout.mask(roi, thickness)
    p = ten_core.prepare(ref, views, hidden=hidden)
    estimates = ten_blend.candidates(p)
    target = (roi.data[:, :, hidden].astype(float) - lo) / (hi - lo)
    smooth = gaussian_filter(target, (1.0, 1.0, 0.0))
    grad = np.hypot(*np.gradient(smooth, *roi.spacing[:2], axis=(0, 1)))
    mask = grad >= np.quantile(grad, 0.9, axis=(0, 1), keepdims=True)
    scores = {}
    for name, x in estimates.items():
        diff = abs(np.moveaxis(p.project(x)[hidden], 0, -1) - target)
        scores[name] = [
            float(diff.mean()),
            float(diff[mask].mean()),
            float(np.quantile(diff, 0.95)),
        ]
    if not np.isfinite(list(scores.values())).all():
        raise ValueError("Nonfinite comparison")
    return scores


def show(stream, shape, spacing, scores, volumes):
    if set(scores) != set(METHODS):
        raise ValueError("Incomplete withheld results")
    header = ten_view.header(shape, spacing, {"local": "Local study"}, scores)
    for key, extras in (
        ("names", {"average": "Equal average", "adaptive": "Adaptive blend"}),
        (
            "notes",
            {
                "average": "Give the Gaussian mixture and tensor diffusion equal weight everywhere.",
                "adaptive": "Use more tensor diffusion where local intensity changes rapidly and more Gaussian mixture in uniform regions.",
            },
        ),
    ):
        header[key] = {k: v for k, v in header[key].items() if k in METHODS} | extras
    before, after = ten_view.PAGE.read_text().split("<!--VOLUMES-->")
    stream.write(before.replace("All ten methods", "Both components of each blend"))
    for key, volume in zip(METHODS, volumes, strict=True):
        if volume.shape != shape:
            raise ValueError("Different display grids")
        ten_view.embed(stream, "local", key, volume)
    end = after.replace('$("second").value="tensor"', '$("second").value="adaptive"')
    if end == after:
        raise ValueError("Missing default comparison")
    stream.write(
        end.replace("/*DATA*/", json.dumps(header, allow_nan=False).replace("<", r"\u003c"))
    )


def build(manifest, volumes, base, parent, out):
    private_output(out)
    original = ten_local.check(out)
    stamp = sealed(out / "experiment.json")
    code = sources()
    baseline = fusion_build.check(out.parent / "fusion-16")
    _, _, (_, before) = frozen(manifest, base, parent)

    def check_inputs():
        if (
            sealed(parent / "checked.json") != baseline["parent"]
            or {k: sealed(volumes / (k + ".nii.gz")) for k in KEYS} != baseline["inputs"]
        ):
            raise ValueError("Different inputs")

    check_inputs()
    _, local = registered(manifest, volumes, KEYS)
    image, thickness = local["source"]
    roi = crop(image, np.concatenate([mesh.points for mesh in before.values()]))
    views = []
    for k in KEYS[1:]:
        slab = Slab.prepare(*local[k])
        views.append(replace(slab, image=slab.image.with_data(slab.image.data.astype("f"))))
    lo, hi = original["window"]
    ref = Slab.prepare(roi.with_data((roi.data.astype("f") - lo) / (hi - lo)), thickness)
    p = ten_core.prepare(ref, views)
    files = {}
    estimates = ten_blend.candidates(p)
    for name, x in estimates.items():
        path = out / (name + ".nii.gz")
        data = np.moveaxis(x, 0, -1) * (hi - lo) + lo
        if name in EXTRA:
            files[path.name] = ten_local.write_volume(path, data, p.affine)
        else:
            saved = load_nifti(path)
            if not np.allclose(saved.affine, p.affine, rtol=1e-6, atol=1e-5) or not np.array_equal(
                data, saved.data
            ):
                raise ValueError("Unmatched full reconstruction")
    del p, estimates
    scores = {"linear": original["scores"]["linear"], **audit(roi, thickness, views)}
    if any(scores[k] != original["scores"][k] for k in METHODS if k not in EXTRA):
        raise ValueError("Different holdout")
    page = out / "blend.html"
    reference = load_nifti(out / "linear.nii.gz")

    def display():
        for key in METHODS:
            v = load_nifti(out / (key + ".nii.gz"))
            if not np.allclose(reference.affine, v.affine):
                raise ValueError("Unmatched grids")
            yield (v.data - lo) / (hi - lo)

    with page.open("x") as stream:
        show(stream, reference.shape, reference.spacing, scores, display())
    files[page.name] = write_sidecar(page)
    check_inputs()
    if (
        original != ten_local.check(out)
        or code != sources()
        or stamp != sealed(out / "experiment.json")
        or any(sealed(out / k) != v for k, v in files.items())
    ):
        raise ValueError("Changed experiment")
    put(
        out / "blend.json",
        {
            "parent": stamp,
            "files": files,
            "scores": scores,
            "code": code,
            "retrospective": True,
            "clinical_validation": False,
        },
    )
    print("Verified blend and follow-up viewer")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "volumes", "base", "parent", "out"):
        parser.add_argument(name, type=Path)
    build(**vars(parser.parse_args()))
