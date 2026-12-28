"""Numerical controls using only synthetic timing, geometry and intensity phantoms."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from trasluz.core.hashing import HashMismatch, write_sidecar
from trasluz.core.volume import Volume, load_nifti, save_nifti
from trasluz.mesh.surface import TriangleMesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contrast
import prepare_scan
import scanner
import slabs

TIMING = {"tr_ms": 2300.0, "te_ms": 87.0, "inversion_ms": []}


def test_echo_and_inversion_null():
    pd, t1, t2 = 0.7, 820.0, 95.0
    expected = pd * (1 - np.exp(-2300 / t1)) * np.exp(-87 / t2)
    assert contrast.echo(TIMING, (pd, t1, t2)) == pytest.approx(expected)
    ti = -t1 * np.log((1 + np.exp(-2300 / t1)) / 2)
    assert abs(contrast.echo(dict(TIMING, inversion_ms=[ti]), (pd, t1, t2))) < 1e-12
    for bad in ({"te_ms": -1}, {"inversion_ms": [1, 2]}, {"tr_ms": np.inf}):
        with pytest.raises(ValueError):
            contrast.echo(TIMING | bad, (pd, t1, t2))


def test_virtual_t2_is_local():
    a = contrast.constants(TIMING, ["A", "B"], {"B": 45})
    b = contrast.constants(TIMING, ["A", "B"], {"B": 160})
    np.testing.assert_array_equal(a[:-1], b[:-1])
    assert 0 < a[-1] < b[-1]
    with pytest.raises(ValueError):
        contrast.constants(TIMING, ["A"], {"B": 1})


def test_aperture_noise_and_magnitude():
    sig = np.ones((14, 26)) * 0.3
    sig[::2] -= 0.7
    np.testing.assert_array_equal(contrast.magnitude(sig, (1, 1)), abs(sig))
    np.testing.assert_allclose(contrast.magnitude(sig, (1, 1), bandwidth=0.7), 0.05, atol=1e-6)
    noise = contrast.magnitude(sig, (1, 1), 0.01, seed=8)
    np.testing.assert_array_equal(noise, contrast.magnitude(sig, (1, 1), 0.01, seed=8))
    assert (noise >= 0).all() and not np.allclose(noise, abs(sig))


@pytest.mark.parametrize("sign", [1, -1])
def test_no_validation_leakage_or_erased_negative_phase(sign):
    x = np.tile(np.eye(3, dtype="f"), (1600, 1))
    train = np.arange(len(x)) % 2 == 0
    y = x @ np.array([0.1, 0.15, 0.72])
    prior = sign * np.array([0.11, 0.32, 0.32])
    shared, local = contrast.calibrate(x, y, train, prior, 2)
    assert shared[1] == shared[2] and local[0] == shared[0]
    assert 0 < sign * local[1] < sign * local[2]
    y[~train] = np.nan
    np.testing.assert_array_equal(contrast.calibrate(x, y, train, prior, 2), (shared, local))


def test_asymmetric_slab_orientation_and_gap():
    # Plane index (i,j,k) maps to (-j+7,i,k*4) in the phantom.
    grid = np.zeros((9, 12, 11), "f")
    grid[5, 7, 4] = 1
    grid[4, 3, 6] = 1
    plane = np.array([[0, -1, 0, 7], [1, 0, 0, 0], [0, 0, 4, 0], [0, 0, 0, 1.0]])
    field = slabs.slabs(np.eye(4), [grid], plane, (12, 8, 3), 3, depths=3, blur=0)
    out = np.zeros((12, 8, 3))
    block = field["0"]
    out[tuple(map(slice, field["start"], field["start"] + block.shape))] = block / 65535
    assert out[7, 2, 1] == pytest.approx(1 / 3)
    assert np.count_nonzero(out) == 1
    plane[:3, 1] += plane[:3, 0]
    with pytest.raises(ValueError):
        slabs.slabs(np.eye(4), [grid], plane, (12, 8, 3), 3)


def test_graded_center_does_not_fill_exterior():
    vertices = np.array([[x, y, z] for x in (0, 16) for y in (0, 11) for z in (0, 6)])
    faces = np.array(
        [
            [0, 1, 3],
            [0, 3, 2],
            [4, 6, 7],
            [4, 7, 5],
            [0, 4, 5],
            [0, 5, 1],
            [2, 3, 7],
            [2, 7, 6],
            [0, 2, 6],
            [0, 6, 4],
            [1, 5, 7],
            [1, 7, 3],
        ]
    )
    box = TriangleMesh(vertices, faces)
    for kind in ("disc", "bone"):
        _, (p, center) = slabs.lattice(box, kind)
        assert (p >= center).all() and center.max() > 0.9 and np.any((p > 0.9) & (center < 0.2))
        assert p.sum() * slabs.STEP**3 == pytest.approx(16 * 11 * 6, rel=0.03)
    with pytest.raises(ValueError):
        slabs.lattice(TriangleMesh(vertices, faces[:-1]), "bone")


def test_reject_swapped_axes_or_unverified_frames():
    grid = Volume(np.zeros((8, 7, 5)), np.eye(4))
    view = SimpleNamespace(axis=2, image=grid, thickness=1)
    row = dict(
        TIMING,
        shape=grid.shape,
        spacing=grid.spacing,
        accepted=True,
        direction=grid.direction,
        frames=list(range(5)),
        thickness_mm=1,
        field_T=2,
        max_pixel_disagreement=0,
        max_corner_origin_mm=0,
    )
    assert prepare_scan.timing(row, view)["te_ms"] == 87
    for bad in ({"direction": -grid.direction}, {"accepted": False}, {"frames": [1] * 5}):
        with pytest.raises(ValueError):
            prepare_scan.timing(row | bad, view)


def test_heldout_pixel_changes_leave_predictions_unchanged(tmp_path):
    grid = Volume(np.ones((38, 23, 4), "f"), np.diag([-1, 1, 3, 1]))
    src = tmp_path / "test.nii.gz"
    part = scanner.DISCS[-1]
    guide = {"parts": {part: {"kind": "disc"}}}
    geom = {"files": [part]}
    outputs = []
    for run in range(2):
        folder = tmp_path / str(run)
        for sub in ("fractions", "grids", "images"):
            (folder / sub).mkdir(parents=True)
        a = grid.data.copy()
        a[:, :, 1::2] = run * 8
        save_nifti(grid.with_data(a), src)
        row = dict(TIMING, hash=write_sidecar(src))
        p = np.full(grid.shape, 65535, dtype="u2")
        p[:3] = 0
        center = p.copy()
        center[:10] = 0
        np.savez(
            folder / "fractions" / (part + ".npz"),
            test_0=p,
            test_1=center,
            test_start=np.zeros(3, int),
        )
        result = scanner.scan(folder, tmp_path, "test", row, guide, geom)
        saved = load_nifti(folder / "grids/test-synthetic.nii.gz")
        np.testing.assert_allclose(saved.affine, grid.affine)
        im = np.asarray(Image.open(folder / "images/test-2-local.png"))
        np.testing.assert_array_equal(im, scanner.byte(saved.data[:, :, 1].T))
        assert not im[:, :3].any()
        outputs.append((saved.data, result))
    np.testing.assert_array_equal(outputs[0][0], outputs[1][0])
    assert outputs[0][1]["scores"] != outputs[1][1]["scores"]
    assert outputs[0][1]["weights"] == outputs[1][1]["weights"]
    src.write_bytes(b"changed")
    with pytest.raises(HashMismatch):
        scanner.scan(folder, tmp_path, "test", row, guide, geom)


def test_inversion_can_cancel_in_one_voxel():
    pulse = TIMING | {"inversion_ms": [240.0]}
    signed = np.array([contrast.echo(pulse, (1.0, a, 80.0)) for a in (190.0, 990.0)])
    assert signed[0] > 0 > signed[1]
    ratio = -signed[1] / (signed[0] - signed[1])
    weights = np.array([[ratio, 1 - ratio]])
    assert (weights @ abs(signed)).item() > 0.1
    mixed = (weights @ signed).reshape(1, 1)
    assert contrast.magnitude(mixed, (1, 1)).item() < 1e-10
