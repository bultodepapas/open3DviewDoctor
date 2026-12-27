"""Analytic interfaces in synthetic, anisotropic MR-like volumes only."""

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.special import ndtr

from trasluz.core.hashing import sha256_file, verify_sidecar, write_sidecar
from trasluz.core.volume import Volume, save_nifti
from trasluz.mesh import TriangleMesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support_map import aggregate, analyse, observe, run, summary

I = np.eye(4)
N = np.array([[1.0, 0.0, 0.0]])
O = np.zeros((1, 3))
SY = np.array([0.0, 1.0, 0.0])
SZ = np.array([0.0, 0.0, 1.0])


def image(offset, rotate=False, sign=1, slope=0.0):
    a = np.diag([0.3, 0.5, 4.0, 1.0])
    a[:3, 3] = [-12.0, -20.0, -4.0]
    if rotate:
        a = a[[0, 2, 1, 3]]
    x = np.arange(81) * 0.3 - 12
    z = np.arange(3) * 4.0 - 4
    y = np.sqrt(1 - slope**2) * x[:, None, None] + slope * z[None, None, :]
    grey = 100 + sign * 30 * ndtr((y - offset) / 0.30)
    return Volume(np.broadcast_to(grey, (81, 81, 3)).astype("f"), a)


def patch():
    return TriangleMesh([[0.0, -0.4, -0.4], [0.0, 0.4, -0.4], [0.0, 0.0, 0.4]], [[0, 1, 2]])


@pytest.mark.parametrize("offset", [-1.2, -0.77, -0.26, 0.0, 0.43, 0.88, 1.24])
def test_two_orientations_opposite_contrast(offset):
    views = [("source", image(offset), I), ("cross", image(offset, True, -1), I)]
    doc, z = analyse({"patch": patch()}, views)
    assert doc["total"]["counts"]["corroborated"] == 3
    assert doc["total"]["area_fraction"]["corroborated"] == pytest.approx(1.0)
    assert np.all(z["patch"] == 2)
    np.testing.assert_allclose(z["patch__shift"], offset, atol=0.065)


def test_conflict():
    views = [("source", image(0.6), I), ("cross", image(-0.6, True, -1), I)]
    doc, z = analyse({"patch": patch()}, views)
    assert doc["total"]["counts"]["conflict"] == 3
    assert np.all(z["patch"] == 3)
    assert np.all(z["patch__shift"] == 0)
    assert doc["total"]["corroborated_mean_abs_mm"] is None


def test_same_orientation_does_not_replicate():
    for names, axis in [(("source", "cross"), -SZ), (("fit1", "fit2"), SY)]:
        fields = [
            (names[0], np.array([0.1, np.nan]), SZ),
            (names[1], np.array([0.1, np.nan]), axis),
        ]
        code, shift = aggregate(fields)
        np.testing.assert_array_equal(code, [1, 0])
        np.testing.assert_array_equal(shift, [0.0, 0.0])


def test_third_disagreeing_view_vetoes_pair():
    base = np.array([0.0, 0.1, np.nan, np.nan])
    fit = np.array([0.25, 0.2, np.nan, 0.25])
    other = np.array([0.75, 0.25, np.nan, np.nan])
    code, shift = aggregate([("source", base, SZ), ("fit1", fit, SY), ("fit2", other, SY)])
    np.testing.assert_array_equal(code, [3, 2, 0, 1])
    np.testing.assert_allclose(shift, [0.0, 0.175, 0.0, 0.0])


@pytest.mark.parametrize("slope", [0.5, -0.50])
def test_tilt_compensation(slope):
    normals = np.array([[np.sqrt(1 - slope**2), 0.0, slope]])
    vertex = np.array([[0.0, 0.0, 0.8]])
    expected = 0.4
    offset = expected + slope * 0.8
    result = observe(image(offset, slope=slope), I, vertex, normals)[0]
    assert result[0] == pytest.approx(expected, abs=0.065)


def test_no_through_plane_leak():
    img = image(0.1)
    img.data[:, :, 1] = 15
    assert np.isnan(observe(img, I, [[0.0, 0.0, 0.65]], N)[0][0])


@pytest.mark.parametrize(
    "point,normal",
    [
        ([0.0, 0.0, 1.5], N),
        ([12.0, 0.0, 0.0], N),
        ([0.0, 0.0, 0.0], SZ[None]),
        ([0.0, 0.0, 0.0], np.array([[0.6, 0.8, 0.0]])),
        ([0.0, 0.0, 20.0], N),
    ],
)
def test_abstain_gap_field_and_angle(point, normal):
    assert np.isnan(observe(image(0), I, np.array([point]), normal)[0][0])


def test_two_peaks_and_distant_edge():
    a = image(-0.95)
    b = image(0.95)
    double = a.with_data(a.data - b.data)
    assert np.isnan(observe(double, I, O, N)[0][0])
    assert np.isnan(observe(image(2.0), I, O, N)[0][0])


def test_registered_coordinates():
    m = np.array(
        [[0.0, 1.0, 0.0, -0.5], [-1.0, 0.0, 0.0, 0.8], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    )
    result = observe(image(0.2), m, O, SY[None])[0]
    assert result[0] == pytest.approx(0.7, abs=0.065)
    m[0, 1] = -1.0
    with pytest.raises(ValueError, match="Rigid"):
        observe(image(0.2), m, O, N)


def test_area_weighted():
    values = summary(np.array([2, 2, 3]), np.array([0.1, 0.8, 0.0]), np.array([1.0, 2.0, 7.0]))
    assert values["area_fraction"]["corroborated"] == pytest.approx(0.3)
    assert values["corroborated_aligned_fraction"] == pytest.approx(1 / 3)


def test_cli_inputs(tmp_path):
    base, ax, out = [tmp_path / name for name in ["base", "ax", "out"]]
    base.mkdir()
    ax.mkdir()
    save_nifti(image(0.35), base / "source.nii.gz")
    save_nifti(image(0.0), base / "native.nii.gz")
    for name in ("source", "native"):
        shutil.copyfile(base / (name + ".nii.gz"), ax / (name + ".nii.gz"))
    save_nifti(image(0.35, True, -1), ax / "fit2.nii.gz")
    # Missing files for rejected and reserved views must never be opened.
    yes = {"matrix": I.tolist(), "accepted": True}
    for directory, series in [
        (base, {"cross": {"accepted": False}, "stir": yes, "ax3": yes, "t1": yes}),
        (ax, {"fit1": {"accepted": False}, "fit2": yes}),
    ]:
        inputs = {f.name: sha256_file(f) for f in directory.glob("*.nii.gz")}
        (directory / "registration.json").write_text(
            json.dumps({"series": series, "inputs": inputs})
        )
    model = tmp_path / "model.npz"
    np.savez(model, patch__v=patch().points, patch__f=patch().triangles)
    write_sidecar(model)
    doc = run(base, ax, model, out)
    assert set(doc["views"]) == {"fit2", "source"}
    assert verify_sidecar(out / "support.npz") == doc["support_sha256"]
    verify_sidecar(out / "support.json")
    with np.load(out / "support.npz", allow_pickle=False) as z:
        np.testing.assert_array_equal(z["patch"], [2, 2, 2])
        assert z["patch"].dtype == np.uint8
    (ax / "native.nii.gz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Mismatched"):
        run(base, ax, model, out)


def stress():
    """Reproduce both sensitivity experiments without changing the CLI."""
    from unittest.mock import patch as replace

    import support_map

    baseline = support_map.gradients
    for seed, factors in [(837, [1.5]), (431, [1.5, 2.5, 3.5])]:
        for multiplier in factors:

            def threshold(frame, pitch, sigma, factor=multiplier):
                x, y, floor = baseline(frame, pitch, sigma)
                mag = np.hypot(x, y)
                m = np.median(mag)
                return x, y, max(floor, m + factor * np.median(abs(mag - m)))

            rng = np.random.default_rng(seed)
            if seed == 837:
                groups = [(1.0, ref, 150) for ref in (0.0, 0.39, 0.86, 1.28)] + [(0.0, 0.0, 150)]
            else:
                groups = [(contrast, None, 160) for contrast in (1.0, 0.25, 0.125, 0.0)]
            with replace.object(support_map, "gradients", threshold):
                for contrast, fixed, repeats in groups:
                    rows = []
                    for _ in range(repeats):
                        scans = []
                        x = rng.uniform(-0.15, 0.15)
                        p = np.array([[x, 0.0, 0.0]])
                        ref = rng.uniform(-0.8, 0.8) if fixed is None else fixed
                        for name, rot, sign in [("source", False, 1), ("cross", True, -1)]:
                            vol = image(ref + x, rotate=rot, sign=sign)
                            vol.data[:] = contrast * vol.data + rng.normal(0.0, 2.0, vol.shape)
                            val, axis, _ = observe(vol, I, p, N)
                            scans.append((name, val, axis))
                        code, shift = aggregate(scans)
                        rows.append((code[0], abs(shift[0] - ref)))
                    arr = np.array(rows)
                    hit = arr[:, 0] == 2
                    print(
                        seed,
                        multiplier,
                        contrast,
                        fixed,
                        np.bincount(arr[:, 0].astype(int), minlength=4),
                        np.percentile(arr[hit, 1], [50, 95, 100])
                        if hit.any() and contrast
                        else None,
                        flush=True,
                    )


if __name__ == "__main__":
    stress()
