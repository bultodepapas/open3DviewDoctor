"""Offline interpolation experiment on the registered, same-contrast fit subset."""

import argparse
import os
from dataclasses import replace
from pathlib import Path

import numpy as np
import weave
import weave_view
from assess import frozen, private_output
from elastic import Slab
from inputs import FIT, document, registered, sealed
from reference import put

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import Volume, load_nifti, save_nifti

HERE = Path(__file__).resolve().parent
FILES = (
    "weave.py",
    "weave_view.py",
    "weave_view.html.in",
    "weave_build.py",
    "weave_trial.py",
    "cross-results/weave.json",
)
KEYS = ("source", "ax3", "ax4", "ax5")


def crop(image, points):
    """Retain native pixel centres, all source planes and a 16 mm in-plane margin."""
    q = image.patient_to_index(points)
    pad = 16 / np.asarray(image.spacing[:2])
    low = np.maximum(0, np.floor(q[:, :2].min(0) - pad).astype(int))
    high = np.minimum(image.shape[:2], np.ceil(q[:, :2].max(0) + pad).astype(int) + 1)
    if np.any(high - low < 3):
        raise ValueError("Empty reference region")
    affine = image.affine.copy()
    affine[:3, 3] = image.index_to_patient(np.array([[*low, 0]]))[0]
    return Volume(image.data[low[0] : high[0], low[1] : high[1], :], affine)


def check(out):
    private_output(out)
    meta = document(out / "weave.json")
    if (
        not sealed(out / "weave.json")
        or any(sha256_file(HERE / k) != v for k, v in meta["code"].items())
        or set(meta["code"]) != set(FILES)
        or set(meta["inputs"]) != set(KEYS)
        or set(meta["files"]) != {"estimated.nii.gz", "coverage.nii.gz", "interpolar.html"}
        or any(sealed(out / k) != v for k, v in meta["files"].items())
    ):
        raise ValueError("Unverified interpolation")
    return meta


def build(manifest, volumes, base, parent, out):
    private_output(out)
    code = {k: sha256_file(HERE / k) for k in FILES}
    data, _, (_, before) = frozen(manifest, base, parent)
    proof = document(parent / "checked.json")
    if (
        data["method"] != "twin"
        or not proof["blender_reopened"]
        or not proof["checks"]["passed"]
        or proof["inputs"]["frozen.json"] != sealed(parent / "frozen.json")
        or not set(KEYS) <= set(FIT)
    ):
        raise ValueError("Expected a verified version 14")
    _, local = registered(manifest, volumes, KEYS)
    sources = {k: sealed(volumes / (k + ".nii.gz")) for k in KEYS}
    if any(sources[k] != data["acquisitions"][k] for k in KEYS):
        raise ValueError("Different acquisitions")
    image, thick = local["source"]
    roi = crop(image, np.concatenate([mesh.points for mesh in before.values()]))
    lo, hi = map(float, np.percentile(roi.data, [0.25, 99.8]))
    if not hi > lo:
        raise ValueError("No contrast in reference")
    ref = Slab.prepare(roi.with_data((roi.data.astype("f") - lo) / (hi - lo)), thick)
    views = []
    for k in KEYS[1:]:
        slab = Slab.prepare(*local[k])
        views.append(replace(slab, image=slab.image.with_data(slab.image.data.astype("f"))))
    factor = 3
    result = weave.reconstruct(ref, views, factor=factor)
    if not result.support.any():
        raise ValueError("No intersecting rays passed")
    if not np.array_equal(result.linear[:, :, ::factor], ref.image.data):
        raise ValueError("Reference samples changed")
    out.mkdir(mode=0o700)
    files = {}
    for name, values in (
        ("estimated.nii.gz", result.fused * (hi - lo) + lo),
        ("coverage.nii.gz", result.support.astype("u1")),
    ):
        path = out / name
        save_nifti(Volume(values, result.affine), path)
        test = load_nifti(path)
        if not np.array_equal(test.data, values) or not np.allclose(
            test.affine, result.affine, rtol=1.0e-6, atol=1.0e-5
        ):
            raise ValueError("Volume round trip failed")
        files[name] = write_sidecar(path)
    path = out / "interpolar.html"
    with path.open("x") as f:
        f.write(
            weave_view.render(
                ref.image.data,
                result.linear,
                result.fused,
                result.support,
                np.linalg.norm(result.affine[:3, :3], axis=0),
                factor,
            )
        )
    files[path.name] = write_sidecar(path)
    if any(sealed(volumes / (k + ".nii.gz")) != v for k, v in sources.items()):
        raise ValueError("Acquisition changed during interpolation")
    put(
        out / "weave.json",
        {
            "files": files,
            "inputs": sources,
            "code": code,
            "parent": sealed(parent / "checked.json"),
            "crop_affine": roi.affine.tolist(),
            "reference_range": [lo, hi],
            "factor": factor,
            "derived": True,
            "clinical_validation": False,
        },
    )
    check(out)
    print("Verified interpolation and saved volumes")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "volumes", "base", "parent", "out"):
        parser.add_argument(name, type=Path)
    build(**vars(parser.parse_args()))
