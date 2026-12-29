"""Acquisition, displacement, boundary and reproducibility tests on generated data only."""

import base64
import io
import json
from dataclasses import replace

import fusion_volume
import numpy as np
import pytest
import ten_ablation
import ten_core
import ten_local
import ten_models
import ten_motion
import ten_report
import ten_scenes
import ten_transfer
import ten_trial
import ten_view
import weave_trial

from trasluz.core.volume import load_nifti


def test_operator_replays_previous_fusion_and_exact_data_gradient():
    ref, others, truth, _ = ten_scenes.scene(11002, "twist")
    p = ten_core.prepare(ref, others, hidden=(3, 6))
    old = fusion_volume.reconstruct(ref, others, hidden=(3, 6))
    assert p.coverage.any()
    np.testing.assert_array_equal(p.pilot, np.moveaxis(old.fused, 2, 0))
    np.testing.assert_array_equal(p.project(p.pilot), np.moveaxis(old.prediction, 2, 0))
    np.testing.assert_allclose(p.affine, truth.affine)
    rng = np.random.default_rng(6)
    x = p.pilot.astype(float)
    v = rng.normal(size=x.shape)
    v /= np.linalg.norm(v)

    def value(u):
        d = p.retained @ u.reshape(len(u), -1) - p.observed.reshape(len(p.observed), -1)
        total = np.sum(d * d) * 0.5
        for b, y, w in p.blocks:
            residual = np.abs(b @ u.ravel() - y)
            clipped = np.minimum(residual, 0.105)
            total += w * np.sum(clipped * (residual - 0.5 * clipped))
        return total

    eps = 1.0e-5
    analytic = np.sum(p.gradient(x) * v)
    assert (value(x + eps * v) - value(x - eps * v)) / (2 * eps) == pytest.approx(
        analytic, abs=1e-6
    )
    assert np.linalg.norm(p.gradient(x + v) - p.gradient(x)) <= p.bound * 1.00001


@pytest.mark.parametrize("hidden", [(0,), (8,), (-1,), (2, 2), (2.2,), ([1, 2],)])
def test_require_unique_bracketed_integers(hidden):
    ref, other, *_ = weave_trial.scene(54, "bands")
    with pytest.raises(ValueError, match="unique interior"):
        ten_core.prepare(ref, [other], hidden=hidden)


def test_erasure_before_each_model_and_input_immutability():
    ref, others, _, _ = ten_scenes.scene(11001, "shell")
    poisoned = ref.image.data.copy()
    poisoned[:, :, 4] = 1.0e12
    alt = replace(ref, image=ref.image.with_data(poisoned), noise=1e5, scale=1e4)
    x = ten_core.prepare(ten_trial.erase(ref, 4), others, hidden=(4,))
    y = ten_core.prepare(alt, others, hidden=(4,))
    assert len(ten_models.MODELS) == 10
    assert not x.pilot.flags.writeable and not x.initial.flags.writeable
    for method in ten_models.METHODS:
        a = ten_models.estimate(x, method)
        b = ten_models.estimate(y, method)
        np.testing.assert_array_equal(a, b)
        assert np.isfinite(a).all()
    with pytest.raises(ValueError, match="Unknown"):
        ten_models.estimate(x, "unsupported")


def test_monotone_transport_conserves_mass_and_recovers_endpoints():
    rng = np.random.default_rng(13)
    a = 0.06 + rng.random((9, 11))
    b = 0.06 + rng.random((9, 11))
    for t, img in zip([0, 0.35, 1], ten_motion._lines(a, b, [0, 0.35, 1]), strict=True):
        np.testing.assert_allclose(img.sum(1), ((1 - t) * a + t * b).sum(1), atol=1e-11)
        if t in [0, 1]:
            np.testing.assert_allclose(img, a if not t else b, atol=1.0e-11)
    out = ten_motion.transport_pair(a, b, [0.2, 0.5])
    rev = ten_motion.transport_pair(b.T, a.T, [0.8, 0.5])
    np.testing.assert_allclose(out, rev.transpose(0, 2, 1), atol=1.0e-10)
    np.testing.assert_allclose(ten_motion.transport_pair(a, a, [0.4])[0], a, atol=1.0e-10)
    with pytest.raises(ValueError, match="positive"):
        next(ten_motion._lines(a, -b, [0.5]))


def test_flow_moves_a_bright_blob_to_the_intermediate_position():
    x, y = np.mgrid[-14:15, -11:12]

    def blob(cx):
        return np.exp(-((x - cx) ** 2 + y**2) / 12.0)

    a, b = blob(-1.5), blob(1.5)
    (middle,) = ten_motion.flow_pair(a, b, [0.5], np.ones(2), 4.0, 0.025)
    assert abs(middle - blob(0)).mean() < abs((a + b) * 0.5 - blob(0)).mean()
    (reverse,) = ten_motion.flow_pair(b, a, [0.5], np.ones(2), 4.0, 0.025)
    np.testing.assert_allclose(reverse, middle)


def test_boundary_distances_use_physical_pitch_and_missing_surfaces_pay():
    image = np.zeros((5, 4, 3))
    image[2:] = 1
    pitch = np.array([2.0, 0.7, 0.9])
    a = ten_trial.surface(image, pitch)
    np.testing.assert_array_equal(a[:, 0], 3.0)
    image[2] = 0
    b = ten_trial.surface(image, pitch)
    assert ten_trial.shape_errors(a, b, 12.0) == (2.0, 2.0)
    assert ten_trial.shape_errors(a, b[:0], 12.0) == (12.0, 12.0)


def test_offline_plane_encoding_and_nifti_roundtrip(tmp_path):
    ref, others, truth, _ = ten_scenes.scene(11001, "rician")
    result = ten_models.reconstruct(ref, others, "tensor")
    path = tmp_path / "tensor.nii.gz"
    ten_local.write_volume(path, result.fused, result.affine)
    np.testing.assert_array_equal(load_nifti(path).data, result.fused.astype("f"))
    np.testing.assert_allclose(load_nifti(path).affine, truth.affine, atol=1.0e-5)
    s = io.StringIO()
    ten_view.embed(s, "case", "tensor", result.fused)
    text = s.getvalue().split(">")[1].split("<")[0]
    w, h, n = result.fused.shape
    stride = 4 * ((w * h * 2 + 2) // 3)
    assert len(text) == stride * n
    for i in (0, 4, n - 1):
        plane = base64.b64decode(text[i * stride : (i + 1) * stride])
        arr = np.frombuffer(plane, dtype="<u2").reshape(h, w).T / 65535
        np.testing.assert_allclose(arr, result.fused[:, :, i].clip(0, 1), atol=8.0e-6)
    scores = ten_local.withheld(ref.image, ref.thickness, others)
    assert set(scores) == set(ten_models.METHODS)
    assert np.isfinite(list(scores.values())).all()


def test_trial_receipts_report_and_condition_matrix():
    folder = ten_report.FOLDER
    data = ten_report.payload(folder)
    assert data == json.loads((folder / "summary.json").read_bytes())
    assert ten_report.render(data) == (folder / "comparison.html").read_text()
    assert set(data["names"]) == set(ten_models.METHODS)
    assert len(ten_transfer.verify(folder)) == 12 * 4 * 12
    assert data["standard"]["count"] == 50 and data["transfer"]["count"] == 70
    assert not any(data["controls"].values())
    assert ten_ablation.verify(folder) == data["rays"]
    rows = list(ten_trial.verify(folder).values())
    for invalid in (rows[:-1], rows + rows[:1]):
        with pytest.raises(ValueError, match="Missing condition"):
            ten_trial.check(invalid, ten_trial.TEST)
    rows[0]["inserted"] = float("nan")
    with pytest.raises(ValueError, match="Invalid error"):
        ten_trial.check(rows, ten_trial.TEST)
