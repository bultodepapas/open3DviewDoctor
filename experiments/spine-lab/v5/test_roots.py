"""Synthetic signal controls for the axial review experiment. No study needed."""

import json

import numpy as np
import pytest
from roots import inspect_stack, run, support
from scipy.spatial.transform import Rotation

from trasluz.core.hashing import HashMismatch, sha256_file, verify_sidecar, write_sidecar
from trasluz.core.volume import Volume, save_nifti


def phantom(
    pitch=(0.36, 0.48),
    thickness=3.0,
    step=4.0,
    x0=2.0,
    drift=0.11,
    amplitudes=(0.85,) * 5,
    ridge=False,
    noise=0.012,
):
    """Average a translating Gaussian depression over pixels and rectangular slabs."""
    i, j = np.indices((101, 79))
    x, y = (i - 50) * pitch[0], (j - 39) * pitch[1]
    interior = x**2 + y**2 <= 9**2
    planes = []
    truth = []
    rng = np.random.default_rng(422)
    for k, amp in enumerate(amplitudes):
        offset = x0 + drift * (k - 2) * step
        truth.append([50 + offset / pitch[0], 39 - 1.5 / pitch[1]])

        # Separable averaging with 3 samples per pixel axis and 17 through-plane.
        def bell(r):
            return np.exp(-0.5 * (r / 0.55) ** 2)

        width = np.mean(
            [
                bell(x + u * pitch[0] - offset - drift * z * thickness)
                for z in np.arange(-8, 9) / 17
                for u in (-1 / 3, 0, 1 / 3)
            ],
            axis=0,
        )
        height = (
            1
            if ridge
            else np.mean([bell(y + v * pitch[1] + 1.5) for v in (-1 / 3, 0, 1 / 3)], axis=0)
        )
        signal = np.where(interior, 1 - amp * width * height, 0.15)
        planes.append(signal + rng.normal(0, noise, signal.shape))
    data = np.stack(planes, axis=-1).astype(np.float32)
    affine = np.eye(4)
    affine[:3, :3] = Rotation.from_rotvec([0.2, -0.3, 0.4]).as_matrix() @ np.diag([*pitch, -step])
    affine[:3, 3] = [45, -34, 19]
    return Volume(data, affine), np.broadcast_to(interior[..., None], data.shape), np.array(truth)


@pytest.mark.parametrize(
    ("pitch", "thickness", "step"),
    [
        ((0.3, 0.3), 1.8, 2.0),
        ((0.36, 0.48), 3, 4),
        ((0.65, 0.51), 5, 5.5),
    ],
)
def test_localization_and_repetition_across_sampling(pitch, thickness, step):
    image, mask, truth = phantom(pitch, thickness, step)
    report = inspect_stack(image, mask, thickness)
    assert report["counts"] == {"raw": 5, "stable": 5, "confirmed": 5}
    for row, target, n in zip(report["slices"], truth, [1, 2, 2, 2, 1], strict=True):
        (p,) = row["points"]
        assert np.linalg.norm(([p["x"], p["y"]] - target) * pitch) < 0.5
        assert p["neighbors"] == n and p["repeats"] == 3 and p["contrast"] > 0
        assert row["trials"] == [1, 1, 1]


@pytest.mark.parametrize(
    "changes",
    [
        {"amplitudes": (0,) * 5, "noise": 0.08},
        {"amplitudes": (-0.85,) * 5},
        {"ridge": True},
        {"x0": 8.0, "drift": 0},
        {"drift": 0.65, "x0": 0},
        {"step": 7},
        {"step": 5.5},
    ],
)
def test_negative_controls(changes):
    image, mask, _ = phantom(**changes)
    report = inspect_stack(image, mask, 3)
    assert report["counts"]["confirmed"] == 0
    assert all(not row["points"] for row in report["slices"])


def test_never_bridge_skipped_slice_or_match_another_stack():
    for amps in [(0.85, 0, 0.85), (0.85,), (0, 0.85, 0)]:
        image, mask, _ = phantom(amplitudes=amps)
        counts = inspect_stack(image, mask, 3)["counts"]
        assert counts["stable"] == np.count_nonzero(amps)
        assert counts["confirmed"] == 0


def test_mutual_support_uses_mm_and_rejects_ambiguous_pairs():
    a, b = [(0, 0), (6, 0)], [(3, 0)]
    assert len(support(a, b, [0.25, 0.75], 1.5)) == 0
    assert len(support(a[:1], b, [0.25, 0.75], 1.5)) == 1
    assert len(support(a[:1], b, [0.75, 0.25], 1.5)) == 0


def test_repeating_non_anatomic_artifact_can_survive():
    image, mask, _ = phantom(drift=0)
    # Fixed blemish copied into all slices. Repeatability is insufficient for identity.
    repeated = np.repeat(image.data[..., :1], image.shape[2], axis=-1)
    assert inspect_stack(image.with_data(repeated), mask, 3)["counts"]["confirmed"] == 5


def test_weak_contrast_does_not_gain_support_from_looser_threshold_alone():
    image, mask, _ = phantom(amplitudes=(0.20,) * 5)
    report = inspect_stack(image, mask, 3)
    trials = np.sum([r["trials"] for r in report["slices"]], axis=0)
    assert trials.tolist() == [0, 4, 0]
    assert report["counts"]["confirmed"] == 0


def test_partial_repeatability_is_reported_and_can_be_filtered():
    image, mask, _ = phantom(amplitudes=(0.25,) * 5)
    report = inspect_stack(image, mask, 3)
    assert report["counts"] == {"raw": 4, "stable": 4, "confirmed": 3}
    assert [p["repeats"] for r in report["slices"] for p in r["points"]] == [2] * 3


def test_uniform_and_insufficient_interior_are_distinct():
    image, mask, _ = phantom()
    flat = image.with_data(np.zeros_like(image.data))
    assert inspect_stack(flat, mask, 3)["slices"][0]["status"] == "constant_intensity"
    empty = inspect_stack(image, np.zeros_like(mask), 3)
    assert empty["slices"][0]["status"] == "insufficient_interior"
    with pytest.raises(ValueError, match="thickness"):
        inspect_stack(image, mask, 0)


def stage(folder):
    image, _, truth = phantom()
    path = folder / "ax2.nii.gz"
    save_nifti(image, path)
    matrix = np.eye(4)
    matrix[:3, :3] = Rotation.from_rotvec([0.15, 0.22, 0.06]).as_matrix()
    matrix[:3, 3] = [-50, 32, 6]
    # Slab k=4 contains the box at its centre, but its occupancy is only 0.63.
    vertices = [[x, y, z] for z in (-0.5, 4.1) for x, y in ((30, 25), (70, 25), (70, 53), (30, 53))]
    pts = (image.index_to_patient(vertices) - matrix[:3, 3]) @ matrix[:3, :3]
    faces = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7]]
    for i in range(4):
        j = (i + 1) % 4
        faces.extend([[i, j, j + 4], [i, j + 4, i + 4]])
    model = folder / "final.npz"
    np.savez(model, spinal_canal__v=pts, spinal_canal__f=faces)
    write_sidecar(model)
    reg = {
        "inputs": {path.name: sha256_file(path)},
        "series": {
            "ax2": {"accepted": True, "matrix": matrix.tolist()},
            "ax1": {"accepted": False},
            "fit1": {"accepted": True},
        },
    }
    (folder / "registration.json").write_text(json.dumps(reg))
    acq = folder / "acquisition.json"
    info = {
        "accepted": True,
        "shape": image.shape,
        "spacing": image.spacing,
        "direction": image.direction.tolist(),
        "thickness_mm": 3,
    }
    acq.write_text(json.dumps({"ax2": info}))
    write_sidecar(acq)
    return truth


def test_cli_inputs_projection_and_provenance(tmp_path):
    truth = stage(tmp_path)
    result = run(tmp_path, tmp_path)
    verify_sidecar(tmp_path / "roots.json")
    verify_sidecar(tmp_path / "raices.html")
    html = (tmp_path / "raices.html").read_text()
    assert "default-src 'none'" in html and "<!--PAYLOAD-->" not in html
    payload = json.loads(html.split('id="payload">')[1].split("</script>")[0])
    assert len(payload) == 1 and payload[0]["number"] == 2
    assert len(payload[0]["scans"]) == len(truth)
    assert payload[0]["report"]["slices"] == result["series"]["ax2"]["slices"]
    assert "inputs" not in html and str(tmp_path) not in html
    assert set(result["series"]) == {"ax1", "ax2"}
    assert result["series"]["ax1"] == {"accepted": False}
    rows = result["series"]["ax2"]["slices"]
    assert rows[-1]["eligible_mm2"] == 0
    for row, target in zip(rows[:-1], truth[:-1], strict=True):
        (p,) = row["points"]
        np.testing.assert_allclose([p["x"], p["y"]], target, atol=0.55)
    (tmp_path / "ax2.nii.gz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        run(tmp_path, tmp_path)
    (tmp_path / "final.npz").write_bytes(b"changed")
    with pytest.raises(HashMismatch):
        run(tmp_path, tmp_path)


def test_pose_mismatch_stops_export(tmp_path):
    stage(tmp_path)
    pose = tmp_path / "pose.json"
    pose.write_text(json.dumps({"registration_sha256": {"base": "wrong"}}))
    write_sidecar(pose)
    with pytest.raises(ValueError, match="pose audit"):
        run(tmp_path, tmp_path)
    assert not (tmp_path / "raices.html").exists()
