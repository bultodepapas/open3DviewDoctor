"""Owner-only replay of the fixed synthesis recipe. No fitting to review images."""

import argparse
import os
from dataclasses import replace
from pathlib import Path

import fusion_build
import fusion_holdout
import numpy as np
import synthesis_model as model
import synthesis_surface
import synthesis_trial
import ten_blend
import ten_core
import ten_followup
import ten_local
from assess import frozen, private_output
from elastic import Slab
from inputs import document, registered, sealed
from reference import copy_checked, put
from scipy.ndimage import gaussian_filter
from weave_build import KEYS, crop

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import load_nifti

HERE = Path(__file__).resolve().parent
METHODS = ("linear", "fusion", "mixture", "tensor", "adaptive", "synthesis")
EXTRAS = {"recipe.json", "scene.blend", "model.glb"}


def sources():
    synthesis_trial.verify()
    return {
        **synthesis_trial.signatures(model.FOLDER),
        **{
            k: sha256_file(HERE / k)
            for k in (
                "synthesis_local.py",
                "synthesis_surface.py",
                "synthesis-results/validation.json",
                "ten_local.py",
                "fusion_holdout.py",
            )
        },
    }


def previous(folder, parent, volumes):
    ten = ten_local.check(folder)
    old = document(folder / "blend.json")
    if (
        old["parent"] != sealed(folder / "experiment.json")
        or old["code"] != ten_followup.sources()
        or set(old["files"]) != {"adaptive.nii.gz", "average.nii.gz", "blend.html"}
        or any(sealed(folder / k) != v for k, v in old["files"].items())
        or set(old["scores"]) != set(ten_followup.METHODS)
        or any(old["scores"][k] != ten["scores"][k] for k in METHODS[:-2])
    ):
        raise ValueError("Unmatched version 19")
    initial = fusion_build.check(folder.parent / "fusion-16")
    if initial["parent"] != sealed(parent / "checked.json") or initial["inputs"] != {
        k: sealed(volumes / (k + ".nii.gz")) for k in KEYS
    }:
        raise ValueError("Unmatched version 16")
    return ten, old, initial


def data(manifest, volumes, base, parent, initial):
    _, _, (_, before) = frozen(manifest, base, parent)
    _, local = registered(manifest, volumes, KEYS)
    image, thickness = local["source"]
    roi = crop(image, np.concatenate([mesh.points for mesh in before.values()]))
    bounds = np.percentile(roi.data, [0.25, 99.8])
    if not np.allclose(roi.affine, initial["crop_affine"]) or not np.array_equal(
        bounds, initial["reference_range"]
    ):
        raise ValueError("Unmatched crop")
    views = []
    for k in KEYS[1:]:
        slab = Slab.prepare(*local[k])
        views.append(replace(slab, image=slab.image.with_data(slab.image.data.astype("f"))))
    return roi, thickness, views


def predict(roi, thickness, views, window, folder, out, spec):
    lo, hi = window
    ref = Slab.prepare(roi.with_data((roi.data.astype("f") - lo) / (hi - lo)), thickness)
    p = ten_core.prepare(ref, views)
    c = ten_blend.candidates(p)
    files = {}
    for name in METHODS[:-1]:
        key = name + ".nii.gz"
        saved = load_nifti(folder / key)
        x = p.initial if name == "linear" else c[name]
        if not np.allclose(saved.affine, p.affine, rtol=1e-6, atol=1e-5) or not np.array_equal(
            saved.data, np.moveaxis(x, 0, -1) * (hi - lo) + lo
        ):
            raise ValueError("Different baseline volume")
        files[key] = copy_checked(folder / key, out / key)
    print("Verified earlier reconstructions", flush=True)
    x = model.estimate(p, c, spec)
    files["synthesis.nii.gz"] = ten_local.write_volume(
        out / "synthesis.nii.gz", np.moveaxis(x, 0, -1) * (hi - lo) + lo, p.affine
    )
    return files


def withheld(roi, thickness, views, spec):
    ref, hidden, lo, hi = fusion_holdout.mask(roi, thickness)
    p = ten_core.prepare(ref, views, hidden=hidden)
    c = ten_blend.candidates(p)
    c["synthesis"] = model.estimate(p, c, spec)
    target = (roi.data[:, :, hidden].astype(float) - lo) / (hi - lo)
    grad = np.hypot(
        *np.gradient(gaussian_filter(target, (1.0, 1.0, 0.0)), *roi.spacing[:2], axis=(0, 1))
    )
    mask = grad >= np.quantile(grad, 0.9, axis=(0, 1), keepdims=True)
    results = {}
    for name in METHODS:
        projected = (
            p.initial[hidden * ten_core.FACTOR] if name == "linear" else p.project(c[name])[hidden]
        )
        err = np.abs(np.moveaxis(projected, 0, -1) - target)
        results[name] = [float(err.mean()), float(err[mask].mean()), float(np.quantile(err, 0.95))]
    return results


def check(out):
    private_output(out)
    run = document(out / "run.json")
    geometry = run["geometry"]
    if (
        run["sources"] != sources()
        or set(run["files"]) != EXTRAS | {k + ".nii.gz" for k in METHODS}
        or any(sealed(out / k) != v for k, v in run["files"].items())
        or set(run["scores"]) != set(METHODS)
        or any(
            len(x) != 3 or not np.isfinite(x).all() or min(x) < 0 for x in run["scores"].values()
        )
        or run["files"]["recipe.json"] != run["sources"]["recipe"]
        or geometry["modified"]
        or geometry["edition"] != "GOLD 03"
        or any(run["files"][k] != geometry["files"][k] for k in ("scene.blend", "model.glb"))
        or not run["retrospective"]
        or run["clinical_validation"]
    ):
        raise ValueError("Invalid synthesis release")
    return run


def build(manifest, volumes, base, parent, surface, gold, folder, out):
    private_output(out)
    if out.parent.resolve() != surface.parent.resolve():
        raise ValueError("Keep the two runs as siblings")
    code = sources()
    spec = model.load()
    geometry = synthesis_surface.verify(manifest, volumes, base, parent, surface, gold)
    old = previous(folder, parent, volumes)
    ten, prior, initial = old
    receipt = sealed(folder / "blend.json")
    roi, thickness, views = data(manifest, volumes, base, parent, initial)
    if ten["window"] != initial["reference_range"]:
        raise ValueError("Different reference scaling")
    print("Verified original inputs and geometry", flush=True)
    out.mkdir(mode=0o700)
    files = predict(roi, thickness, views, ten["window"], folder, out, spec)
    print("Generated new estimate", flush=True)
    scores = withheld(roi, thickness, views, spec)
    if any(scores[k] != prior["scores"][k] for k in METHODS[:-1]):
        raise ValueError("Baseline holdout changed")
    print("Verified withheld replay", flush=True)
    for key in ("model.glb", "scene.blend"):
        files[key] = copy_checked(surface / key, out / key)
    recipe = out / "recipe.json"
    with recipe.open("xb") as f:
        f.write((model.FOLDER / "recipe.json").read_bytes())
    from trasluz.core.hashing import write_sidecar

    files[recipe.name] = write_sidecar(recipe)
    if (
        code != sources()
        or receipt != sealed(folder / "blend.json")
        or old != previous(folder, parent, volumes)
        or geometry != synthesis_surface.verify(manifest, volumes, base, parent, surface, gold)
    ):
        raise ValueError("Source changed during reconstruction")
    put(
        out / "run.json",
        {
            "sources": code,
            "files": files,
            "geometry": geometry,
            "surface_run": surface.name,
            "previous": receipt,
            "scores": scores,
            "window": ten["window"],
            "retrospective": True,
            "clinical_validation": False,
        },
    )
    check(out)
    print("Verified reconstruction package")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "volumes", "base", "parent", "surface", "gold", "folder", "out"):
        parser.add_argument(name, type=Path)
    build(**vars(parser.parse_args()))
