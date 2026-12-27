"""Reconcile enhanced MR geometry and pixel samples with the staged LPS grids."""

import json
import re
import sys
from pathlib import Path

import numpy as np
import pydicom

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import load_nifti


def frames(root):
    seen = set()
    for f in sorted(root.rglob("*.dcm")):
        ds = pydicom.dcmread(f, stop_before_pixels=True)
        if ds.Modality != "MR" or not hasattr(ds, "PerFrameFunctionalGroupsSequence"):
            continue
        if ds.SOPInstanceUID in seen:
            continue
        seen.add(ds.SOPInstanceUID)
        yield f, ds


def audit(root, base, axial, out):
    volumes = {}
    for folder, names in [(base, "source|stir|cross|t1|ax[0-9]+"), (axial, "fit[0-9]+")]:
        reg = json.loads((folder / "registration.json").read_text())
        for file, digest in reg["inputs"].items():
            name = file.removesuffix(".nii.gz")
            if not re.fullmatch(names, name):
                continue
            if digest != sha256_file(folder / file):
                raise ValueError("Changed volume")
            volumes[name] = (
                load_nifti(folder / file),
                reg["series"].get(name, {"accepted": True})["accepted"],
            )
    results = {}
    studies = set()
    matched = set()
    for file, ds in frames(root):
        shared = ds.SharedFunctionalGroupsSequence[0]
        rows = ds.PerFrameFunctionalGroupsSequence
        positions = np.array([f.PlanePositionSequence[0].ImagePositionPatient for f in rows], float)
        pixels = None
        for name, (image, accepted) in volumes.items():
            w, h, n = image.shape
            if (ds.Columns, ds.Rows) != (w, h):
                continue
            expected = image.index_to_patient(np.column_stack([np.zeros((n, 2)), np.arange(n)]))
            distances = np.linalg.norm(expected[:, None, :] - positions, axis=2)
            ids = distances.argmin(1)
            if distances.min(1).max() > 0.01 or len(set(ids)) != n:
                continue
            if pixels is None:
                pixels = pydicom.dcmread(file).pixel_array
            thick = []
            echo = []
            spacing = []
            samples = []
            angle = []
            scales = []
            timing = shared.MRTimingAndRelatedParametersSequence[0]
            for k, i in enumerate(ids):
                info = rows[i]
                m = info.PixelMeasuresSequence[0]
                thick.append(float(m.SliceThickness))
                spacing.append(float(m.get("SpacingBetweenSlices", image.spacing[2])))
                axes = (
                    np.array(info.PlaneOrientationSequence[0].ImageOrientationPatient)
                    .reshape(2, 3)
                    .astype(float)
                )
                np.testing.assert_allclose(axes, image.direction[:, :2].T, atol=2e-5)
                np.testing.assert_allclose(m.PixelSpacing[::-1], image.spacing[:2], atol=2e-5)
                echo.append(float(info.MREchoSequence[0].EffectiveEchoTime))
                scale = info.PixelValueTransformationSequence[0]
                slope, intercept = float(scale.RescaleSlope), float(scale.RescaleIntercept)
                scales.append(slope)
                decoded = pixels[i].T.astype(float) * slope + intercept
                samples.append(float(np.max(abs(decoded - image.data[:, :, k]))))
                angle.append(
                    float(np.degrees(np.arccos(np.clip(abs(image.direction[2, 2]), 0, 1))))
                )
            if max(samples) > 0.01 or max(thick) - min(thick) > 1e-5:
                raise ValueError("Inconsistent pixel transform or slice thickness")
            if name in results:
                raise ValueError("Ambiguous series match")
            matches = {(ds.SOPInstanceUID, int(i)) for i in ids}
            if matches & matched:
                raise ValueError("Reused DICOM frame")
            matched.update(matches)
            studies.add(ds.StudyInstanceUID)
            results[name] = {
                "accepted": accepted,
                "shape": image.shape,
                "spacing": image.spacing,
                "nominal_spacing_mm": spacing[0],
                "thickness_mm": thick[0],
                "angle_from_axial": angle[0],
                "tr_ms": float(timing.RepetitionTime),
                "te_ms": echo[0],
                "inversion_ms": [
                    float(x)
                    for x in shared.MRModifierSequence[0].get("InversionTimes", [])
                    if float(x) > 0
                ],
                "field_T": float(ds.MagneticFieldStrength),
                "frames": [int(i) + 1 for i in ids],
                "different_scalings": len(set(scales)),
                "max_corner_origin_mm": float(distances.min(1).max()),
                "max_pixel_disagreement": max(samples),
                "direction": image.direction.tolist(),
            }
    if set(results) != set(volumes) or len(studies) != 1:
        raise ValueError("Incomplete or mixed studies")
    print("Verified original frames", len(matched), "groups", len(results))
    record = out / "acquisition.json"
    record.write_text(json.dumps(results, indent=2, allow_nan=False))
    write_sidecar(record)


def context(root, base, out):
    main = load_nifti(base / "source.nii.gz")
    sig = sha256_file(base / "source.nii.gz")
    candidates = {}
    for file in sorted(root.rglob("segment/labels.nii.gz")):
        src = file.parents[1] / "ingest"
        if not any(sig == sha256_file(v) for v in src.rglob("*.nii.gz")):
            continue
        vol = load_nifti(file)
        if vol.shape == main.shape and np.allclose(vol.affine, main.affine):
            candidates[sha256_file(file)] = file
    if len(candidates) != 1:
        raise ValueError("Provide an unambiguous completed source run")
    digest, file = next(iter(candidates.items()))
    labels = load_nifti(file)
    mapping = json.loads((file.parent / "structures.json").read_text())["structures"]
    keys = (
        "iliopsoas_",
        "autochthon_",
        "iliac_artery_",
        "iliac_vena_",
        "aorta",
        "inferior_vena_cava",
    )
    masks = {}
    for row in mapping:
        if row["key"].startswith(keys):
            masks[row["key"]] = labels.data == row["label"]
    np.savez_compressed(out / "context.npz", **masks)
    write_sidecar(out / "context.npz")
    results = {
        "source": sig,
        "label_digest": digest,
        "voxels": {k: int(m.sum()) for k, m in masks.items()},
    }
    (out / "context.json").write_text(json.dumps(results, indent=2))
    print(results["voxels"])


if __name__ == "__main__":
    root, base, axial, out = map(Path, sys.argv[1:])
    audit(root, base, axial, out)
    context(root, base, out)
