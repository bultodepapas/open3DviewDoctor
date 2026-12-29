"""Analytic checks on invented arrays only."""

from types import SimpleNamespace

import numpy as np
import pytest
from assess import paired
from benchmark_shell import acquisitions, run, shape
from elastic import BOUND, Evidence, Slab, agree, observe, preserve_faces, refine, trim
from publish_shell import corners, stack
from reconstruct import locks
from scipy.special import ndtr
from shell_phantom import make_case

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh


def step(sign=1):
    # Reflected, oblique world frame. A local normal projects onto the same
    # signed physical offset from the tangent on each slice.
    angle = 0.4
    c, s = np.cos(angle), np.sin(angle)
    rotation = np.array([[c, -s, 0], [s, c, 0], [0, 0, -1]])
    affine = np.eye(4)
    affine[:3, :3] = rotation * [0.5, 0.65, 3]
    affine[:3, 3] = [13, -10, 18]
    grid = Volume(np.zeros((60, 50, 9)), affine)
    point = grid.index_to_patient(np.array([30, 25, 4.3]))
    normal = rotation @ np.array([0.8, 0.0, 0.6])
    x = grid.index_to_patient(np.moveaxis(np.indices(grid.shape), 0, -1))
    sigma = np.hypot(0.8 * 0.35, 0.6 * 2 / 2.355)
    intensity = 75 + sign * 47 * ndtr(((x - point) @ normal - 0.6) / sigma)
    return grid.with_data(intensity), point, normal


@pytest.mark.parametrize("sign", [-1, 1])
def test_oblique_signed_step_in_plane_only(sign):
    grid, point, normal = step(sign)
    series = Slab.prepare(grid, 2)
    result = observe(series, point[None], normal[None])
    assert result.shift[0] == pytest.approx(0.6) and result.weight[0] > 0
    # No sensitivity to pixels on a different plane with the same scale and noise.
    grid.data[:, :, 5] = -1e6
    repeat = observe(series, point[None], normal[None])
    assert repeat.shift == result.shift and repeat.weight == result.weight
    between = grid.index_to_patient([[30, 25, 4.45]])
    assert observe(series, between, normal[None]).weight[0] == 0
    assert observe(series, point[None], grid.direction[:, 2][None]).weight[0] == 0
    assert observe(series, grid.index_to_patient([[1, 0, 4]]), normal[None]).weight[0] == 0


def test_ambiguous_geometry_and_drift_abstain():
    grid, point, normal = step()
    with pytest.raises(ValueError):
        Slab.prepare(grid, 4)
    bad = grid.affine.copy()
    bad[0, 1] += 0.1
    with pytest.raises(ValueError):
        Slab.prepare(Volume(grid.data, bad), 2)
    for level in [np.zeros(grid.shape), np.indices(grid.shape)[0]]:
        slab = Slab.prepare(grid.with_data(level), 2)
        for wide in [True, False]:
            assert observe(slab, point[None], normal[None], wide=wide).weight[0] == 0


def test_conflict_and_missing_support_are_vetoes():
    a = Evidence(np.array([0.4, 0.45, 0.45]), np.ones(3))
    b = Evidence(np.array([0.6, 0.3, 0.3]), np.array([0.5, 0, 1]))
    c = Evidence(np.array([-1, -1, -0.5]), np.array([0, 0, 0.5]))
    vote = agree([a, b, c])
    np.testing.assert_allclose(vote.weight, [1.5, 0, 0])
    np.testing.assert_allclose(vote.shift, [0.7 / 1.5, 0, 0])


def test_contacts_clip_and_fixed_vertices():
    labels, affine, views, _ = make_case(11, "clean")
    mesh = shape(labels, affine)
    fixed = locks(mesh, [mesh], Volume(labels, affine), 1)
    assert fixed.all()
    fixed = mesh.points[:, 0] < 0
    delta, allowed, _ = refine(mesh, list(acquisitions(views)), fixed)
    assert allowed.any() and not allowed[fixed].any()
    assert (delta[~allowed] == 0).all()
    polish = trim(mesh, delta, allowed)
    assert np.linalg.norm(polish - delta, axis=1).max() <= 0.12 + 1e-9
    assert np.all(np.linalg.norm(polish, axis=1) <= np.linalg.norm(delta, axis=1) + 1e-12)
    final = preserve_faces(mesh, polish)
    assert np.linalg.norm(final, axis=1).max() <= BOUND
    assert (final[~allowed] == 0).all()
    with pytest.raises(ValueError):
        trim(mesh, delta, np.zeros(len(fixed), bool))
    move = -2 * (mesh.points - mesh.points.mean(0))
    move[1:] = 0
    safe = preserve_faces(mesh, move)
    after = TriangleMesh(mesh.points + safe, mesh.triangles)
    assert np.all((mesh.area_vectors() * after.area_vectors()).sum(1) > 0)


def test_known_truth_and_decoy():
    for scenario in ("clean", "weak", "decoy", "offset", "flat"):
        result = run(301, scenario)
        assert result["trimmed_flips"] == 0
        if scenario == "flat":
            assert result["supported"] == 0 and result["trimmed"] == result["initial"]
        else:
            assert result["trimmed"] < result["initial"]


def test_native_card_pitch_and_slice_matching():
    grid, _, _ = step()
    xyz = corners(grid, 2)
    np.testing.assert_allclose(
        grid.patient_to_index(xyz),
        [[-0.5, -0.5, 2], [59.5, -0.5, 2], [59.5, 49.5, 2], [-0.5, 49.5, 2]],
    )
    sample = SimpleNamespace(net=0.1)
    old = {k: sample for k in range(1, 5)}
    new = {k: SimpleNamespace(net=0.25) for k in range(2, 6)}
    assert paired([old, new])["delta"] == pytest.approx(0.15)
    assert paired([old, new])["excluded"] == [1, 5]
    del new[2]
    assert paired([old, new])["delta"] is None


def test_preview_contours_use_pixel_centres(monkeypatch):
    from base64 import b64decode

    import publish_shell

    monkeypatch.setattr(publish_shell, "CORE", ("box",))
    arr = np.zeros((10, 11, 12), "u1")
    arr[2:8, 2:8, 2:8] = 1
    grid = Volume(arr, np.diag([0.5, 0.75, 1, 1]))
    mesh = shape(arr, grid.affine)
    data, card = stack("source", grid, [{"box": mesh}] * 2)
    assert data["sx"] == 0.5 and data["sy"] == 0.75
    assert data["slices"][0]["before"] == data["slices"][0]["after"]
    index, pixels, plane = card
    np.testing.assert_array_equal(pixels, arr[:, :, index].T)
    np.testing.assert_allclose(np.array(plane) * 1000, corners(grid, index))
    page = next(p for p in data["slices"] if p["number"] == index + 1)
    lines = np.frombuffer(b64decode(page["before"][0]), dtype="<f4").reshape(-1, 2)
    np.testing.assert_allclose(lines.mean(0), [5, 5], atol=0.15)


def test_noise_scale_is_independent_of_in_plane_storage_order():
    # Fixed stripe noise used to produce a different decision after a harmless transpose.
    b = np.indices((51, 51, 3))[1]
    data = 20 + 50 * (b > 45) + 2 * ndtr((b - 25.9) * 0.5 / 0.35)
    data += np.random.default_rng(42).normal(0, 4, (51, 1, 3))
    aff = np.diag([0.5, 0.5, 3, 1])
    views = [
        Slab.prepare(Volume(data, aff), 2),
        Slab.prepare(Volume(data.transpose(1, 0, 2), aff[:, [1, 0, 2, 3]]), 2),
    ]
    assert views[0].noise == pytest.approx(views[1].noise)
    for wide in (False, True):
        votes = [
            observe(v, np.array([[12.5, 12.5, 3]]), np.array([[0, 1, 0]]), wide=wide) for v in views
        ]
        np.testing.assert_allclose(votes[0].weight, votes[1].weight)
        np.testing.assert_allclose(votes[0].shift, votes[1].shift)


def test_noise_only_stays_fixed():
    labels, affine, pairs, _ = make_case(101, "flat")
    mesh = shape(labels, affine)
    rng = np.random.default_rng(405)
    for _ in range(3):
        views = list(acquisitions([(a + rng.normal(size=a.shape), m) for a, m in pairs]))
        motion, allowed, _ = refine(mesh, views, np.zeros(len(mesh.points), bool))
        assert not allowed.any() and not motion.any()


def test_studio_receipt_cannot_be_rebound_to_a_changed_scene(tmp_path, monkeypatch):
    import publish_shell
    from reference import put

    from trasluz.core.hashing import HashMismatch, write_sidecar

    with pytest.raises(ValueError, match="private"):
        publish_shell.seal(tmp_path)
    monkeypatch.setattr(publish_shell, "private_output", lambda out: None)
    (tmp_path / "checked").touch()
    scene = tmp_path / "scene.blend"
    scene.write_bytes(b"example")
    write_sidecar(scene)
    put(
        tmp_path / "frozen.json",
        {"inputs": {"source": "block"}, "files": {}, "final_contacts": {"passed": True}},
    )
    put(
        tmp_path / "scene-inputs.json",
        {
            "files": {},
            "exporter": publish_shell.sha256_file(
                publish_shell.LAB.parents[1] / "studio/scene_export.py"
            ),
        },
    )
    scene.write_bytes(b"modified")
    with pytest.raises(HashMismatch):
        publish_shell.seal(tmp_path)
    assert not (tmp_path / "checked.json").exists()
