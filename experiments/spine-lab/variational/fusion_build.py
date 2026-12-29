"""Offline interpolation experiment on the registered, same-contrast fit subset."""

import argparse
import os
from dataclasses import replace
from pathlib import Path

import fusion_bench
import fusion_view
import fusion_volume
import numpy as np
import weave
from assess import frozen, private_output
from elastic import Slab
from inputs import FIT, document, registered, sealed
from reference import put
from weave_build import KEYS, crop

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import Volume, load_nifti, save_nifti

HERE = Path(__file__).resolve().parent
FILES = tuple(
    dict.fromkeys(
        (
            *fusion_bench.CODE,
            "weave_view.py",
            "weave_view.html.in",
            "weave_build.py",
            "fusion_view.py",
            "fusion_build.py",
            "fusion-results/bench.json",
        )
    )
)


def check(out):
    private_output(out)
    fusion_bench.verify(HERE / "fusion-results")
    meta = document(out / "fusion.json")
    if (
        not sealed(out / "fusion.json")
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
    fusion_bench.verify(HERE / "fusion-results")
    code = {k: sha256_file(HERE / k) for k in FILES}
    data, _, (_, before) = frozen(manifest, base, parent)
    proof = document(parent / "checked.json")
    if (
        data["method"] != "cross"
        or not proof["blender_reopened"]
        or not proof["checks"]["passed"]
        or proof["inputs"]["frozen.json"] != sealed(parent / "frozen.json")
        or not set(KEYS) <= set(FIT)
    ):
        raise ValueError("Expected a verified version 15")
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
    previous = weave.reconstruct(ref, views, factor=factor)
    result = fusion_volume.reconstruct(ref, views, factor=factor)
    if not np.array_equal(previous.affine, result.affine) or not np.array_equal(
        previous.linear, result.linear
    ):
        raise ValueError("Unmatched comparison")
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
            fusion_view.render(
                ref.image.data,
                result.linear,
                previous.fused,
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
        out / "fusion.json",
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
