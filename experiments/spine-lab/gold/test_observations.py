"""Asymmetric native-grid phantoms for the local GOLD signal overlay."""

import sys
from pathlib import Path

import numpy as np
import pytest
from scipy import ndimage as ndi
from scipy.spatial.transform import Rotation

from trasluz.core.hashing import write_sidecar
from trasluz.core.volume import Volume, load_nifti, save_nifti
from trasluz.simulate.section import plane_of

sys.path.insert(0, str(Path(__file__).resolve().parent))
import observations as obs
from reference import document, put


def pose(rotation, shift):
    mat = np.eye(4)
    mat[:3, :3] = Rotation.from_rotvec(rotation).as_matrix()
    mat[:3, 3] = shift
    return mat


def stage(folder, *, amplitudes=(0.85,) * 4, step=4, edge=False, t1=True, stale=None):
    # The surface, T2, and T1 inhabit three different coordinate frames.
    i, j = np.indices((91, 72))
    x, y = (i - (63 if edge else 51)) * 0.4, (j - 29) * 0.5
    spot = np.exp(-0.5 * (x**2 / 0.55**2 + y**2 / 0.67**2))
    field = np.where((i - 45) ** 2 + (j - 36) ** 2 < 27**2, 1.0, 0.1)
    rng = np.random.default_rng(21)
    data = np.stack(
        [field - a * spot + rng.normal(0, 0.005, field.shape) for a in amplitudes], axis=2
    )
    affine = pose([0.22, -0.1, 0.42], [101, 25, -39]) @ np.diag([0.4, 0.5, -step, 1])
    corners = [(25, 19), (65, 19), (65, 52), (25, 52)]
    # The last slab has its central plane in the solid but insufficient occupancy.
    ijk = [[a, b, c] for c in (-0.5, len(amplitudes) - 0.9) for a, b in corners]
    pts = Volume(data, affine).index_to_patient(ijk)
    faces = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7]]
    for i in range(4):
        j = (i + 1) % 4
        faces.extend([[i, j, j + 4], [i, j + 4, i + 4]])
    path = folder / "gold.npz"
    np.savez(path, spinal_canal__v=pts, spinal_canal__f=faces)
    digest = write_sidecar(path)
    put(folder / "choice.json", {"assembly": "stale" if stale == "mesh" else digest})
    cards, stacks = [], {"ax4": {"accepted": False}, "fit3": {"accepted": False}}

    def add(key, seq, reg, volume, axis):
        path = folder / (key + ".nii.gz")
        save_nifti(volume, path)
        stacks[key] = {
            "seq": seq,
            "accepted": True,
            "thickness": 3,
            "hash": write_sidecar(path),
            "matrix": reg.tolist(),
            "planes": len(amplitudes),
        }
        for n in range(len(amplitudes)):
            m = np.linalg.solve(reg, plane_of(load_nifti(path), axis, n).to_mm)
            if stale == "plane":
                m[0, 3] += 1
            cards.append({"series": key, "slice": n + 1, "accepted": True, "matrix": m.tolist()})

    reg = pose([0.2, 0.1, -0.12], [5, -3, 9])
    add("ax3", "T2", reg, Volume(data.astype("f4"), reg @ affine), 2)
    if t1:
        # Slice axis 0, with reversed slice order. The bright spot is shifted five pixels.
        reg = pose([-0.09, 0.04, 0.21], [7, 2, -6])
        other = np.roll(spot, 5, axis=0)
        new = reg @ affine
        new[:3, 3] += (len(amplitudes) - 1) * new[:3, 2] - 5 * new[:3, 0]
        new[:3, 2] *= -1
        signal = np.stack([other * (n + 1) for n in range(len(amplitudes))])
        add("fit3", "T1", reg, Volume(signal.astype("f4"), new[:, [2, 0, 1, 3]]), 0)
    cards.reverse()
    put(folder / "guide.json", {"cards": cards[::-1] if stale == "order" else cards})
    put(folder / "cards.json", [{"accepted": False}, *cards])
    put(folder / "registration.json", {"stacks": stacks})
    return data, affine


def test_native_isolevels_and_registered_audit(tmp_path):
    data, affine = stage(tmp_path)
    obs.run(tmp_path, tmp_path)
    result = document(tmp_path / "marks.json")
    assert result["counts"] == {"raw": 3, "stable": 3, "closed": 3, "retained": 3, "t1_sampled": 3}
    assert set(result["series"]) == {"ax3"}
    for k, p in enumerate(result["items"]):
        assert p["card"] == 8 - k
        assert p["slice"] == k + 1
        assert p["neighbors"] == [[7], [8, 6], [7]][k]
        assert p["ij"] == [51, 29] and p["repeats"] == 3
        xyz = np.array(p["xyz"])
        assert len(xyz) >= 6 and len(np.unique(xyz, axis=0)) == len(xyz)
        q = Volume(data, affine).patient_to_index(xyz)
        np.testing.assert_allclose(q[:, 2], k, atol=2e-5)
        # Every vertex lies on an actual image edge at the exact intensity level.
        assert np.abs(q[:, :2] - np.rint(q[:, :2])).min(1).max() < 2e-5
        signal = ndi.map_coordinates(data[..., k], q[:, :2].T, order=1)
        np.testing.assert_allclose(signal, p["level"], atol=2e-5)
        assert p["level"] == pytest.approx((p["center"] + p["ring"]) / 2)
        assert p["t1"]["card"] == k + 1
        np.testing.assert_allclose(p["t1"]["ij"], [56, 29], atol=2e-5)
        assert p["t1"]["center"] == pytest.approx(4 - k, abs=2e-5)
        assert p["t1"]["ring_minus_center"] < 0


def test_t1_missing_does_not_change_t2(tmp_path):
    stage(tmp_path, t1=False)
    result = obs.run(tmp_path, tmp_path)
    assert len(result["items"]) == 3
    assert all(p["t1"] is None for p in result["items"])


@pytest.mark.parametrize(
    "changes",
    [
        {"amplitudes": (0.85, 0, 0.85, 0.85)},
        {"amplitudes": (-0.85,) * 4},
        {"step": 5.5},
        {"edge": True},
    ],
)
def test_no_bridge_no_inversion_no_wall(tmp_path, changes):
    stage(tmp_path, **changes)
    result = obs.run(tmp_path, tmp_path)
    assert not result["items"]


@pytest.mark.parametrize("stale", ["order", "plane", "mesh"])
def test_stale_inputs_block_export(tmp_path, stale):
    stage(tmp_path, stale=stale)
    with pytest.raises(ValueError, match="order|mismatch|assembly"):
        obs.run(tmp_path, tmp_path)
    assert not (tmp_path / "marks.json").exists()


def test_no_fabricated_closure():
    data = np.ones((8, 8))
    data[2:6, 2:6] = 0
    inside = np.ones_like(data, bool)
    assert obs.trace(data, inside, [2, 2], 0.5) is not None
    inside[1, 2] = False
    assert obs.trace(data, inside, [2, 2], 0.5) is None
    inside[:] = True
    for point in [(3, 3), (1, 1)]:
        data[point] = 1 - data[point]
        assert obs.trace(data, inside, [2, 2], 0.5) is None
        data[point] = 1 - data[point]
    data[:2, 2] = 0
    assert obs.trace(data, inside, [2, 2], 0.5) is None
