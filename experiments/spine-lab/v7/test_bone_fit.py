"""Synthetic anatomy only. Fixed profiles and an anisotropic two-orientation phantom."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from trasluz.core.hashing import sha256_file, verify_sidecar, write_sidecar
from trasluz.core.volume import Volume, save_nifti
from trasluz.mesh import TriangleMesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bone_fit import LIMITS, Trace, load_view, propose, read, run, solve


def patch():
    return TriangleMesh([[0, 0, 0], [0, 1, 0], [0, 0, 1]], [[0, 1, 2]])


def plane(d, residual=None):
    field = d + 3.0 - np.indices((7, 3, 3))[0]
    return Trace(
        ids=np.arange(3),
        field=field,
        xy=np.tile([3.0, 1, 1], (3, 1)),
        ray=np.tile([1, 0, 0], (3, 1)),
        before=np.full(3, abs(d)),
        target=np.full(3, d),
        residual=np.full(3, d if residual is None else residual),
        weight=np.ones(3),
    )


@pytest.mark.parametrize("tag", LIMITS)
def test_bound_and_clearance(tag):
    m = patch()
    result, stats = solve(m, m.point_normals(), [plane(0.7), plane(0.6)], np.array([1, 1, 0]), tag)
    assert stats["moved"] == 2
    np.testing.assert_allclose(result.points[:, 0], [LIMITS[tag], LIMITS[tag], 0])
    np.testing.assert_array_equal(result.triangles, m.triangles)
    np.testing.assert_array_equal(m.points, patch().points)
    for view in stats["views"].values():
        assert view["mean_before_mm"] > view["mean_after_mm"]


@pytest.mark.parametrize(
    "tag,a,b",
    [
        ("contour", None, None),
        ("contour", plane(0.2), plane(-0.1)),
        ("consensus", plane(0.2), None),
        ("consensus", plane(0.1), plane(0.8)),
        ("residual", plane(0.3, -0.3), None),
        ("contour", plane(0.01), plane(0.27)),
    ],
)
def test_conflict_unsupported_or_local_worsening(tag, a, b):
    m = patch()
    result, stats = solve(m, m.point_normals(), [a, b], np.ones(3), tag)
    np.testing.assert_array_equal(result.points, m.points)
    assert stats["moved"] == 0


def phantom(base, *, parallel=False, all_near=False):
    center = np.array([15.0, 15.0, 15.0])
    radius = 9.0
    ix = np.indices((31, 31, 31)).reshape(3, -1).T
    fine = Volume(
        (41 * (np.linalg.norm(ix - center, axis=1) <= radius)).reshape((31, 31, 31)).astype("u1"),
        np.eye(4),
    )
    for f in ["native", "other"]:
        save_nifti(fine, base / (f + ".nii.gz"))
    for name in ["source", "cross"]:
        a = np.diag([0.5, 0.5, 3.0, 1.0])
        if name == "cross" and not parallel:
            a = a[[0, 2, 1, 3]]
        indices = np.indices((61, 61, 11)).reshape(3, -1).T
        r = np.linalg.norm(indices @ a[:3, :3].T - center, axis=1)
        contrast = 1 / (1 + np.exp((r - radius) / 0.3))
        save_nifti(Volume(contrast.reshape(61, 61, 11).astype("f"), a), base / (name + ".nii.gz"))
    reg = {
        "inputs": {p.name: sha256_file(p) for p in base.glob("*.nii.gz")},
        "series": {"cross": {"accepted": True, "matrix": np.eye(4).tolist()}},
    }
    (base / "registration.json").write_text(json.dumps(reg))
    # A closed octahedron. The first pair of tips is near a spherical edge.
    v = (
        np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1], [-1, 0, 0], [0, -1, 0], [0, 0, -1]]) * 8.5
        + center
    )
    if not all_near:
        v[:, 1:] = (v[:, 1:] - center[1:]) * 0.7 + center[1:]
    f = [[0, 1, 2], [1, 3, 2], [3, 4, 2], [4, 0, 2], [1, 0, 5], [3, 1, 5], [4, 3, 5], [0, 4, 5]]
    return reg, {"vertebrae_L1": TriangleMesh(v, f), "spinal_cord": TriangleMesh(v + 50, f)}


def test_two_grid_transfer_and_immutable_other_parts(tmp_path):
    reg, meshes = phantom(tmp_path)
    baseline = tmp_path / "baseline.npz"
    np.savez_compressed(
        baseline,
        **{k + "__v": m.points for k, m in meshes.items()},
        **{k + "__f": m.triangles for k, m in meshes.items()},
    )
    write_sidecar(baseline)
    out = tmp_path / "fit"
    run(tmp_path, baseline, out)
    verify_sidecar(out / "fit.json")
    manifest = json.loads((out / "fit.json").read_text())
    assert set(manifest["tags"]) == set(LIMITS)
    for tag in LIMITS:
        path = out / (tag + ".npz")
        assert verify_sidecar(path) == manifest["info"]["variants"][tag]["sha256"]
        model = read(path)
        for key, m in meshes.items():
            np.testing.assert_array_equal(model[key].triangles, m.triangles)
            assert model[key].points.dtype == np.float64
        np.testing.assert_array_equal(model["spinal_cord"].points, meshes["spinal_cord"].points)
        if tag != "residual":
            assert manifest["info"]["variants"][tag]["moved_vertices"] > 0
    reg["inputs"]["native.nii.gz"] = "wrong"
    with pytest.raises(ValueError, match="Unverified"):
        load_view(tmp_path, reg, "source", "native.nii.gz")


def test_repeating_a_view_does_not_corroborate(tmp_path):
    _, meshes = phantom(tmp_path, parallel=True)
    with pytest.raises(ValueError, match="orientation"):
        propose(tmp_path, meshes)


def test_small_mesh_rejects_excess_volume_change(tmp_path):
    _, meshes = phantom(tmp_path, all_near=True)
    with pytest.raises(ValueError, match="Unsafe motion"):
        propose(tmp_path, meshes)
