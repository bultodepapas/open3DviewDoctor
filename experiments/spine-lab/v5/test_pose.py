"""Analytic phantoms only. No study data or network required."""

import json

import numpy as np
import pytest
from pose import cr, propose, run, translated
from scipy.spatial.transform import Rotation

from trasluz.core.hashing import sha256_file, verify_sidecar
from trasluz.core.volume import Volume, save_nifti


def affine(xyz=(0, 0, 0), offset=(0, 0, 0)):
    m = np.eye(4)
    m[:3, :3] = Rotation.from_euler("xyz", xyz, degrees=True).as_matrix()
    m[:3, 3] = offset
    return m


SAG = (4, 85, 3)
COR = (83, -4, 0)
AX = (0, 8, -7)
KNOWN = np.array([0.5, -1, 1])
REG = affine((4, -13, 19), (11, -7, 5))


def phantom(angle, reg=None, sign=1):
    frame = affine(angle)
    shape = (96, 91, 7)
    frame[:3, :3] *= [-0.63, 0.68, 3.5]
    frame[:3, 3] = -frame[:3, :3] @ ((np.array(shape) - 1) / 2)
    x, y, z = (frame[:3, :3] @ np.indices(shape).reshape(3, -1) + frame[:3, 3, None]).reshape(
        (3, *shape)
    )
    field = (
        np.sin(x * 0.91 + y * 0.3)
        + np.cos(y * 0.67 + z * 0.4)
        + np.cos(z * 1.02 - x * 0.31)
        + np.sin(y * 0.79 + x * 0.57 - z * 0.36)
    )
    return Volume((20 + sign * field).astype("f"), frame if reg is None else reg @ frame)


def test_oblique_rotation_and_combined_shift_inverted_contrast():
    a = cr.prepared(phantom(SAG), np.eye(4))
    initial = translated(REG, -KNOWN)
    b = cr.prepared(phantom(AX, REG), initial)
    third = cr.prepared(phantom(COR, sign=-1), np.eye(4))
    row = propose(a, b, {"cross": third})
    assert row["recommended"] and row["reason"] == "confirmed"
    np.testing.assert_allclose(row["shift_base_mm"], KNOWN)
    np.testing.assert_allclose(row["candidate_matrix"], REG, atol=1e-10)
    np.testing.assert_allclose(b.matrix, initial)
    assert row["training"][-1]["anchor_indices"] == [0, 2, 4, 6]
    assert row["validation"]["anchor_indices"] == [1, 3, 5]
    assert row["validation"]["trials"][1]["median_ncc"] > 0.995
    assert row["confirmation"]["checks"]["cross"]["trials"][1]["median_ncc"] > 0.98


def test_no_shift_parallel_and_flat():
    a = cr.prepared(phantom(SAG), np.eye(4))
    b = cr.prepared(phantom(COR), np.eye(4))
    assert propose(a, b, {})["reason"] == "original_best"
    assert propose(a, a, {})["reason"] == "training_near_parallel"
    b.volume.data[:] = 0
    assert propose(a, b, {})["reason"] == "training_insufficient_support"


@pytest.mark.parametrize(("target", "third"), [(COR, AX), (AX, COR)])
@pytest.mark.parametrize(
    "delta",
    [
        (1, 0, 0),
        (0, 1, 0),
        (0, 0, 1),
        (-0.5, 0.5, 0),
        (0.8, -0.7, 0.7),
        (-0.5, -1, -1),
        (0, 0, 0),
        (-1.5, 0.5, 0.5),
    ],
)
def test_noisy_translation_sweep(target, third, delta):
    rng = np.random.default_rng(37)
    views = [phantom(SAG), phantom(target, REG), phantom(third, sign=-1)]
    for view in views:
        view.data[:] += rng.normal(0, 0.2, view.data.shape)
    shift = np.array(delta)
    a = cr.prepared(views[0], np.eye(4))
    b = cr.prepared(views[1], translated(REG, -shift))
    other = cr.prepared(views[2], np.eye(4))
    row = propose(a, b, {"third": other})
    if not shift.any():
        assert row["reason"] == "original_best"
        return
    assert row["recommended"]
    error = np.linalg.norm(shift - row["shift_base_mm"])
    if np.array_equal(2 * shift, np.round(2 * shift)):
        assert error == 0
    else:
        assert error < 0.45


def test_validation_and_third_view_can_veto_but_never_retune():
    a = cr.prepared(phantom(SAG), np.eye(4))
    b = cr.prepared(phantom(AX, REG), translated(REG, -KNOWN))
    inconsistent = cr.prepared(phantom(COR), translated(np.eye(4), -KNOWN))
    row = propose(a, b, {"cross": inconsistent})
    assert not row["recommended"] and row["reason"] == "third_conflict"
    missing = propose(a, b, {"similar": a})
    assert not missing["recommended"] and missing["reason"] == "third_unavailable"
    a.volume.data[:, :, 1::2] = 0
    row2 = propose(a, b, {})
    assert not row2["recommended"] and row2["reason"] == "validation_failed"
    assert row2["training"] == row["training"] == missing["training"]
    assert row2["candidate_matrix"] == row["candidate_matrix"]


def test_cli_hashes_rejections_and_holdout_files_never_opened(tmp_path):
    base, fit, out = (tmp_path / k for k in ["base", "fit", "out"])
    source, cross, axial = phantom(SAG), phantom(COR), phantom(AX)
    approved = {"accepted": True, "matrix": np.eye(4).tolist()}
    reject = {**approved, "accepted": False}
    moved = {"accepted": True, "matrix": translated(np.eye(4), -KNOWN).tolist()}
    for folder, volumes, series in [
        (
            base,
            {"cross": cross, "t1": source},
            {"cross": moved, "t1": approved, "ax1": approved, "stir": approved},
        ),
        (fit, {"fit1": axial}, {"fit1": approved, "fit2": reject}),
    ]:
        folder.mkdir()
        inputs = {}
        for key, image in {"source": source, "native": source, **volumes}.items():
            path = folder / (key + ".nii.gz")
            save_nifti(image, path)
            inputs[path.name] = sha256_file(path)
        (folder / "registration.json").write_text(json.dumps({"inputs": inputs, "series": series}))
    before = {p: sha256_file(p) for folder in (base, fit) for p in folder.iterdir()}
    records = run(base, fit, out)["series"]
    verify_sidecar(out / "pose.json")
    assert json.loads((out / "pose.json").read_text())["series"] == records
    assert set(records) == {"source", "t1", "cross", "fit1", "fit2"}
    assert records["cross"]["recommended"]
    assert records["fit2"]["eligible"] is records["fit2"]["recommended"] is False
    assert records["fit2"]["reason"] == "rejected"
    assert before == {p: sha256_file(p) for folder in (base, fit) for p in folder.iterdir()}
    (fit / "fit1.nii.gz").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="changed"):
        run(base, fit, out)
    (fit / "native.nii.gz").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="share inputs"):
        run(base, fit, out)
