"""Synthetic axial pairs only."""

import json

import numpy as np
import pytest
from soft import compare, project, rigid, run

from trasluz.core.hashing import sha256_file, verify_sidecar
from trasluz.core.volume import Volume, save_nifti
from trasluz.mesh.surface import mesh_stats


def sample():
    data = np.zeros((60, 50, 5), dtype=np.int16)
    data[7:29, 8:41, :] = 5101
    data[29:51, 8:41, :] = 5102
    # Oblique and reflected, so index axes cannot stand in for world axes.
    affine = np.array(
        [[0.0, 0.6, 0.0, 3.0], [0.4, 0.0, -2.4, -9.0], [0.3, 0.0, 3.2, 1.0], [0.0, 0.0, 0.0, 1.0]]
    )
    return Volume(data, affine)


def test_conservative_common_fragments():
    a = sample()
    rows, meshes = compare(a, a)
    assert set(meshes) == {5101, 5102}
    assert rows[5111]["reason"] == "absent_label"
    assert rows[5101]["dice"] == 1
    for label, mesh in meshes.items():
        stats = mesh_stats(mesh)
        assert stats.watertight
        assert 0 < stats.signed_volume_mm3 < rows[label]["intersection_mm3"]
        k = a.patient_to_index(mesh.points)[:, 2]
        assert -0.5 < k.min() < 0 and 4 < k.max() < 4.5
    # A common voxel face does not become two coincident surface patches.
    assert a.patient_to_index(meshes[5101].points)[:, 0].max() < 28.5
    assert a.patient_to_index(meshes[5102].points)[:, 0].min() > 28.5


def test_common_coverage_disallows_high_dice_in_sliver():
    a = sample()
    other = Volume(a.data[:18], a.affine)
    rows, meshes = compare(a, other)
    assert not meshes
    assert rows[5101]["dice"] == 1
    assert rows[5101]["coverage_t2"] == 0.5
    assert rows[5101]["coverage_t1"] == 1
    assert rows[5101]["reason"] == "limited_coverage"
    assert np.all(project(a, other)[18:] == -1)


def test_thresholds():
    a = sample()
    shifted = a.with_data(np.roll(a.data, 10, axis=0))
    rows, meshes = compare(a, shifted)
    assert not meshes
    assert rows[5101]["dice"] == pytest.approx(12 / 22)
    assert rows[5101]["reason"] == "low_dice"
    d = a.data.copy()
    d[:, :, 2:] = 0
    d[2:4, 2:4, :] = 5111
    c = a.with_data(d)
    rows, meshes = compare(c, c)
    assert not meshes
    assert rows[5102]["reason"] == "few_planes"
    assert rows[5111]["reason"] == "small_volume"


def test_gap_is_never_bridged():
    a = sample()
    a.data[:, :, 2] = 0
    rows, meshes = compare(a, a)
    assert rows[5101]["reason"] == "fragmented"
    assert not meshes


@pytest.mark.parametrize(
    "invalid", [np.diag([-1.0, 1.0, 1.0, 1.0]), np.diag([1.0, 1.1, 1.0, 1.0]), np.eye(3)]
)
def test_registration_must_be_rigid(invalid):
    with pytest.raises(ValueError):
        rigid(invalid)


def write_pair(tmp_path):
    a = sample()
    out = tmp_path / "out"
    folders = []
    for name, offset in [("ax", 7.0), ("fit", -11.0)]:
        root = tmp_path / name
        root.mkdir()
        folders.append(root)
        pose = np.eye(4)
        pose[:3, 3] = [offset, 6.0, -offset]
        pose[:2, :2] = [[0, -1], [1, 0]]
        if name == "fit":
            pose[:2, :2] = np.eye(2)
        b = Volume(a.data, pose @ a.affine)
        inputs = {}
        for f, v in [("source", a), ("native", a), (name + "2", b)]:
            path = root / (f + ".nii.gz")
            save_nifti(v, path)
            inputs[path.name] = sha256_file(path)
        series = {
            name + "1": {"accepted": name == "fit"},
            name + "2": {"accepted": True, "matrix": pose.tolist()},
            name + "3": {"accepted": True, "matrix": pose.tolist()},
        }
        (root / "registration.json").write_text(json.dumps({"inputs": inputs, "series": series}))
        folder = out / "muscles" / (name + "2")
        folder.mkdir(parents=True)
        save_nifti(b, folder / "mask.nii.gz")
    return *folders, out


def test_export_base_frame_and_blocked_groups(tmp_path):
    base, axial, out = write_pair(tmp_path)
    record = run(base, axial, out)
    assert record["groups"]["ax1"]["reason"] == "registration_not_accepted"
    assert record["groups"]["ax3"]["reason"] == "missing_prediction"
    assert record["parts"]["ax2_5101"]["dice"] == 1
    path = out / "muscle_parts.npz"
    assert record["sha256"] == verify_sidecar(path)
    verify_sidecar(out / "muscle_parts.json")
    with np.load(path, allow_pickle=False) as z:
        assert len(z.files) == 4
        assert z["ax2_5101__v"].dtype == np.float32
        assert z["ax2_5101__f"].dtype == np.int32
        ijk = sample().patient_to_index(z["ax2_5101__v"])
        np.testing.assert_allclose((ijk.min(0) + ijk.max(0)) / 2, [17.5, 24.0, 2.0], atol=1e-4)


def test_wrong_grid(tmp_path):
    base, axial, out = write_pair(tmp_path)
    save_nifti(sample(), out / "muscles/ax2/mask.nii.gz")
    with pytest.raises(ValueError, match="Mask grid"):
        run(base, axial, out)


def test_tampered_image(tmp_path):
    base, axial, out = write_pair(tmp_path)
    (base / "ax2.nii.gz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        run(base, axial, out)
