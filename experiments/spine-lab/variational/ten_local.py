"""Local-only 3D volume experiment. All methods share one registration and one field of view."""

import argparse
import os
from dataclasses import replace
from pathlib import Path

import fusion_build
import fusion_holdout
import numpy as np
import ten_core
import ten_models
import ten_trial
from assess import frozen, private_output
from elastic import Slab
from inputs import document, registered, sealed
from reference import put
from scipy.ndimage import gaussian_filter
from weave_build import KEYS, crop

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import Volume, load_nifti, save_nifti

HERE = Path(__file__).resolve().parent


def sources():
    ten_trial.verify(HERE / "ten-results")
    return {
        **ten_trial.codes(),
        **{
            k: sha256_file(HERE / k)
            for k in (
                "ten_local.py",
                "ten-results/receipt.json",
                "fusion_holdout.py",
                "weave_build.py",
                "fusion_build.py",
            )
        },
    }


def write_volume(path, values, affine):
    data = np.asarray(values, dtype="f")
    if path.exists() or path.is_symlink() or not np.isfinite(data).all():
        raise ValueError("Invalid output")
    save_nifti(Volume(data, affine), path)
    saved = load_nifti(path)
    if not np.array_equal(saved.data, data) or not np.allclose(
        saved.affine, affine, rtol=1e-6, atol=1e-5
    ):
        raise ValueError("Volume round trip failed")
    return write_sidecar(path)


def predict(roi, thickness, views, out, baseline):
    lo, hi = map(float, np.percentile(roi.data, [0.25, 99.8]))
    if not hi > lo:
        raise ValueError("Unusable contrast")
    native = Slab.prepare(roi.with_data((roi.data.astype("f") - lo) / (hi - lo)), thickness)
    p = ten_core.prepare(native, views)
    if not np.allclose(baseline.affine, p.affine, rtol=1e-6, atol=1e-5) or not np.array_equal(
        baseline.data, np.moveaxis(p.pilot, 0, -1) * (hi - lo) + lo
    ):
        raise ValueError("Pilot differs from frozen solver")
    files = {}
    for key in ten_models.METHODS:
        x = ten_models.estimate(p, key)
        name = key + ".nii.gz"
        files[name] = write_volume(out / name, np.moveaxis(x, 0, -1) * (hi - lo) + lo, p.affine)
        del x
        print("Reconstructed", key, flush=True)
    return files, [lo, hi]


def withheld(roi, thickness, views):
    # Entire holdout path including normalization is independent of target pixels.
    ref, hidden, lo, hi = fusion_holdout.mask(roi, thickness)
    p = ten_core.prepare(ref, views, hidden=hidden)
    target = (roi.data[:, :, hidden].astype(float) - lo) / (hi - lo)
    smooth = gaussian_filter(target, (1.0, 1.0, 0.0))
    grad = np.hypot(*np.gradient(smooth, *roi.spacing[:2], axis=(0, 1)))
    edge = grad >= np.quantile(grad, 0.9, axis=(0, 1), keepdims=True)
    result = {}
    for key in ten_models.METHODS:
        x = ten_models.estimate(p, key)
        values = x[hidden * ten_core.FACTOR] if key == "linear" else p.project(x)[hidden]
        err = abs(np.moveaxis(values, 0, -1) - target)
        result[key] = [float(err.mean()), float(err[edge].mean()), float(np.quantile(err, 0.95))]
        del x
        print("Withheld", key, flush=True)
    return result


def check(out):
    private_output(out)
    data = document(out / "experiment.json")
    if (
        not sealed(out / "experiment.json")
        or data["code"] != sources()
        or set(data["scores"]) != set(ten_models.METHODS)
        or data["reference"] != sealed(out.parent / "fusion-16/fusion.json")
        or set(data["files"]) != {key + ".nii.gz" for key in ten_models.METHODS}
        or any(sealed(out / k) != v for k, v in data["files"].items())
        or any(
            len(v) != 3 or not np.isfinite(v).all() or min(v) < 0 for v in data["scores"].values()
        )
    ):
        raise ValueError("Unverified comparison")
    return data


def build(manifest, volumes, base, parent, out):
    private_output(out)
    source = out.parent / "fusion-16"
    meta = fusion_build.check(source)
    _, _, (_, before) = frozen(manifest, base, parent)
    code = sources()
    stamp = sealed(parent / "checked.json")
    inputs = {k: sealed(volumes / (k + ".nii.gz")) for k in KEYS}
    if stamp != meta["parent"] or inputs != meta["inputs"]:
        raise ValueError("Incompatible input")
    _, local = registered(manifest, volumes, KEYS)
    image, thickness = local["source"]
    roi = crop(image, np.concatenate([mesh.points for mesh in before.values()]))
    if not np.allclose(roi.affine, meta["crop_affine"]):
        raise ValueError("Unmatched crop")
    views = []
    for k in KEYS[1:]:
        slab = Slab.prepare(*local[k])
        views.append(replace(slab, image=slab.image.with_data(slab.image.data.astype("f"))))
    out.mkdir(mode=0o700)
    files, window = predict(roi, thickness, views, out, load_nifti(source / "estimated.nii.gz"))
    scores = withheld(roi, thickness, views)
    if (
        code != sources()
        or stamp != sealed(parent / "checked.json")
        or meta != fusion_build.check(source)
        or any(sealed(volumes / (k + ".nii.gz")) != v for k, v in inputs.items())
    ):
        raise ValueError("Input changed during experiment")
    put(
        out / "experiment.json",
        {
            "code": code,
            "files": files,
            "reference": sealed(source / "fusion.json"),
            "scores": scores,
            "window": window,
            "retrospective": True,
            "clinical_validation": False,
        },
    )
    check(out)
    print("Verified volume family")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "volumes", "base", "parent", "out"):
        parser.add_argument(name, type=Path)
    build(**vars(parser.parse_args()))
