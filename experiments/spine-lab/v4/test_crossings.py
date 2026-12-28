"""Analytic phantoms for slice intersection and contrast audits."""

import json

import numpy as np
import pytest
from crossings import compare, direction, line_centres, prepared, run
from scipy.spatial.transform import Rotation

from trasluz.core.hashing import sha256_file, verify_sidecar
from trasluz.core.volume import Volume, save_nifti


def rigid(angle=(0.0, 0.0, 0.0), offset=(0.0, 0.0, 0.0)):
    matrix = np.eye(4)
    matrix[:3, :3] = Rotation.from_euler("xyz", angle, degrees=True).as_matrix()
    matrix[:3, 3] = offset
    return matrix


def phantom(angle, registration=None, flip=1):
    shape = (119, 65, 3)
    frame = rigid(angle)
    frame[:3, :3] *= np.array([0.55 * flip, 0.7, 3.5])
    frame[:3, 3] = -frame[:3, :3] @ ((np.asarray(shape) - 1) / 2)
    x, y, z = (frame[:3, :3] @ np.indices(shape).reshape(3, -1) + frame[:3, 3, None]).reshape(
        (3, *shape)
    )
    field = (
        12.0
        + 2 * np.sin(x * 0.73 + 0.24 * y)
        + np.cos(1.07 * x + 0.2 * z)
        + np.cos(x * 0.2 + 0.4 * y - 0.27 * z)
    )
    if registration is None:
        registration = np.eye(4)
    return Volume(field.astype("f"), registration @ frame)


def test_exact_line_in_two_oblique_planes_with_registration_and_reversed_pixels():
    p = rigid((7, 0, -14), (3, 1, 5))
    q = rigid((0, 17, 0), (4, -1, 2))
    a = prepared(phantom((13, 14, 23), p), p)
    b = prepared(phantom((87, 12, 0), q, -1), q)
    pairs = np.array([[0, 1], [2, 2], [1, 0]])
    shift = np.array([1.0, -1.5, 0.3])
    centres = line_centres(a, b, pairs, shift)
    angle, axis = direction(a, b)
    assert angle > 50
    for t in (-6, 0, 7):
        pts = centres + t * axis
        np.testing.assert_allclose(
            pts @ a.to_index[2, :3] + a.to_index[2, 3], pairs[:, 0], atol=1e-9
        )
        np.testing.assert_allclose(
            (pts - shift) @ b.to_index[2, :3] + b.to_index[2, 3], pairs[:, 1], atol=1e-9
        )
    baseline = compare(a, b)
    assert baseline["baseline"]["median_detail_ncc"] > 0.997
    assert baseline["coverage"]["usable_lines"] == 9


def test_common_support_and_known_offset_recovered_across_contrast_change():
    a = prepared(phantom((0, 0, 0)), np.eye(4))
    target = phantom((76, 0, 0))
    b = prepared(target.with_data(target.data * 3 + 27.0), rigid(offset=(1.0, 0.0, 0.0)))
    report = compare(a, b)
    strongest = report["strongest_probe"]
    assert strongest["axis"] == "L" and strongest["mm"] == 1.0
    assert strongest["median_detail_ncc"] > 0.999
    assert strongest["median_paired_detail_delta"] > 0.10
    assert strongest["fraction_improved"] == 1
    assert len(report["probes"]) == 18
    assert all(row["lines"] == 9 for row in report["probes"])
    assert report["coverage"]["common_support_mm"] > 9 * 40
    assert len(report["by_slice_b"]) == 3


def test_excludes_constant_slices_without_through_plane_smoothing():
    a = prepared(phantom((0, 0, 0)), np.eye(4))
    b = phantom((90, 0, 0))
    b.data[:, :, 1] = 1.0
    report = compare(a, prepared(b, np.eye(4)))
    assert report["coverage"]["usable_lines"] == 6
    assert report["by_slice_b"][1] == {"slice": 2, "lines": 0}
    assert report["baseline"]["median_ncc"] > 0.999
    b.data[:] = 0.0
    report = compare(a, prepared(b, np.eye(4)))
    assert report["status"] == "no_informative_line"
    assert report["baseline"] is None


def test_parallel_or_separated_and_invalid_inputs():
    a = prepared(phantom((0, 0, 0)), np.eye(4))
    assert compare(a, a)["status"] == "near_parallel"
    volume = phantom((90, 0, 0))
    b = prepared(volume, rigid(offset=(130.0, 0.0, 0.0)))
    assert compare(a, b)["status"] == "no_common_span"
    with pytest.raises(ValueError, match="rigid"):
        prepared(volume, np.diag([-1.0, 1.0, 1.0, 1.0]))
    volume.data[0, 0, 0] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        prepared(volume, np.eye(4))


def test_cli_distinguishes_ineligible_and_checks_both_inputs(tmp_path):
    base, axial, out = [tmp_path / k for k in ("base", "axial", "report")]
    src = phantom((0, 0, 0))
    other = phantom((80, 0, 0))
    t1 = rigid((0, 0, 12), (-4, 2, 0))
    approved = {"accepted": True, "matrix": np.eye(4).tolist()}
    for folder, volumes, records in [
        (
            base,
            {"ax1": other, "ax2": other, "t1": Volume(src.data, t1 @ src.affine), "ax3": other},
            {
                "ax1": {"accepted": False},
                "ax2": {**approved, "accepted": False},
                "ax3": approved,
                "t1": {"accepted": True, "matrix": t1.tolist()},
            },
        ),
        (axial, {"fit1": other}, {"fit1": approved}),
    ]:
        folder.mkdir()
        inputs = {}
        for key, vol in {**volumes, "source": src, "native": src}.items():
            name = key + ".nii.gz"
            save_nifti(vol, folder / name)
            inputs[name] = sha256_file(folder / name)
        (folder / "registration.json").write_text(json.dumps({"series": records, "inputs": inputs}))
    first = run(base, out, axial)["pairs"]
    assert first["source__ax1"]["status"] == "skipped_rejected"
    assert first["source__ax2"]["status"] == "skipped_rejected"
    assert first["source__ax3"]["eligible"]
    assert first["t1__fit1"]["baseline"]["median_ncc"] > 0.999
    all_pairs = run(base, out, axial, audit_rejected=True)["pairs"]
    assert all_pairs["source__ax1"]["pose_b"] == "rejected_identity"
    assert all_pairs["source__ax2"]["pose_b"] == "rejected_candidate"
    assert not all_pairs["source__ax1"]["eligible"]
    assert all_pairs["source__ax1"]["status"] == "evaluated"
    verify_sidecar(out / "crossings.json")
    (axial / "fit1.nii.gz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        run(base, out, axial)
    (axial / "native.nii.gz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="share inputs"):
        run(base, out, axial)
