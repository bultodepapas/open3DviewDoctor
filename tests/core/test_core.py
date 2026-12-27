"""The shared contracts. These tests run everywhere, with no GPU and no data."""

import numpy as np
import pytest

from trasluz.core import coords
from trasluz.core.gates import GateResult, Outcome, derive_state
from trasluz.core.hashing import HashMismatch, verify_sidecar, write_sidecar
from trasluz.core.structures import State, Tier, lowest_tier
from trasluz.core.volume import Volume, load_nifti, save_nifti


def test_gltf_conversion_is_a_rotation_not_a_mirror():
    r = coords.LPS_TO_GLTF_ROTATION
    assert np.isclose(np.linalg.det(r), 1.0)
    assert np.allclose(r @ r.T, np.eye(3))
    assert not coords.is_mirror(r)


def test_gltf_axes_mean_what_the_documents_say():
    # 1 m towards the head is +Y in glTF; 1 m towards the patient's left is +X;
    # 1 m towards the patient's front (minus y in LPS) is +Z.
    assert np.allclose(coords.lps_mm_to_gltf_m(coords.PATIENT_SUPERIOR * 1000), [0, 1, 0])
    assert np.allclose(coords.lps_mm_to_gltf_m(coords.PATIENT_LEFT * 1000), [1, 0, 0])
    assert np.allclose(coords.lps_mm_to_gltf_m(-coords.PATIENT_POSTERIOR * 1000), [0, 0, 1])


def test_gltf_round_trip():
    pts = np.random.default_rng(0).normal(size=(50, 3)) * 300
    assert np.allclose(coords.gltf_m_to_lps_mm(coords.lps_mm_to_gltf_m(pts)), pts)


def test_lps_ras_is_a_rotation():
    assert not coords.is_mirror(coords.LPS_RAS)


def _volume():
    affine = np.array(
        [
            [0.0, 0.0, 4.4, -30.0],
            [0.5, 0.0, 0.0, -80.0],
            [0.0, -0.5, 0.0, 120.0],
            [0.0, 0.0, 0.0, 1.0],
        ]
    )
    data = np.arange(4 * 5 * 6, dtype=np.int16).reshape(4, 5, 6)
    return Volume(data=data, affine=affine)


def test_volume_geometry():
    v = _volume()
    assert v.spacing == pytest.approx((0.5, 0.5, 4.4))
    assert v.voxel_volume_mm3 == pytest.approx(0.5 * 0.5 * 4.4)
    ijk = np.array([[1.0, 2.0, 3.0]])
    assert np.allclose(v.patient_to_index(v.index_to_patient(ijk)), ijk)
    # one step along k moves 4.4 mm towards the patient's left
    step = v.index_to_patient([0, 0, 1]) - v.index_to_patient([0, 0, 0])
    assert np.allclose(step, [4.4, 0, 0])


def test_nifti_round_trip_keeps_patient_positions_and_integers(tmp_path):
    v = _volume()
    path = tmp_path / "v.nii.gz"
    save_nifti(v, path)
    w = load_nifti(path)
    assert w.data.dtype == v.data.dtype
    assert np.array_equal(w.data, v.data)
    assert np.allclose(w.affine, v.affine)
    assert np.sign(w.determinant) == np.sign(v.determinant)


def test_nifti_on_disk_is_ras(tmp_path):
    import nibabel as nib

    v = _volume()
    path = tmp_path / "v.nii.gz"
    save_nifti(v, path)
    ras = nib.load(str(path)).affine
    lps_point = v.index_to_patient([1, 2, 3])
    ras_point = ras[:3, :3] @ np.array([1, 2, 3]) + ras[:3, 3]
    assert np.allclose(ras_point, lps_point * [-1, -1, 1])


def test_singular_affine_is_refused():
    with pytest.raises(ValueError):
        Volume(data=np.zeros((2, 2, 2)), affine=np.diag([1.0, 1.0, 0.0, 1.0]))


def test_lowest_tier_wins():
    assert lowest_tier(Tier.A, Tier.B) is Tier.B
    assert lowest_tier(Tier.A, Tier.D, Tier.B) is Tier.D
    assert lowest_tier(Tier.A) is Tier.A


def _gate(kind, outcome):
    return GateResult(gate=3, check="x", kind=kind, outcome=outcome, message="m")


def test_state_from_gates():
    assert derive_state([_gate("soft", Outcome.PASS)]) is State.CONSISTENT
    assert derive_state([_gate("soft", Outcome.PASS), _gate("soft", Outcome.WARN)]) is State.CARE
    assert derive_state([_gate("soft", Outcome.FAIL)]) is State.CARE
    assert derive_state([_gate("hard", Outcome.WARN)]) is State.CARE
    assert derive_state([_gate("soft", Outcome.WARN), _gate("hard", Outcome.FAIL)]) is State.NOT_RELIABLE


def test_hash_sidecar_detects_a_changed_file(tmp_path):
    f = tmp_path / "a.bin"
    f.write_bytes(b"abc")
    write_sidecar(f)
    verify_sidecar(f)
    f.write_bytes(b"abd")
    with pytest.raises(HashMismatch):
        verify_sidecar(f)
