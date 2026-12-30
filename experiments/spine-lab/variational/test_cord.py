"""Synthetic checks for the conservative shell fit and private Blender recipe."""

import json
from pathlib import Path

import cord_fit as fit
import cord_local as local
import cord_review as review
import cord_trial as trial
import elastic
import numpy as np
import pytest

from trasluz.core.hashing import HashMismatch, sha256_file, write_sidecar
from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh
from trasluz.simulate.shapes import box


def propose(mesh, slabs, locked=None):
    if locked is None:
        locked = np.zeros(len(mesh.points), bool)
    return fit.fit(mesh, slabs[:2], locked, slabs[2:])


def test_shell_locks_bound_and_support():
    mesh, truth, slabs = trial.phantom(348, "clean")
    protected = np.arange(len(truth)) % 7 == 0
    result = propose(mesh, slabs, protected)
    moved = np.linalg.norm(result.motion, axis=1)
    assert result.locked[protected].all()
    assert result.locked[np.abs(mesh.points[:, 2]) >= 17].all()
    assert not np.any(moved[result.locked | ~result.allowed])
    assert 0 < moved.max() < fit.BOUND
    assert ((result.votes[:, 1, moved > 0] > 0).sum(0) >= 2).all()
    for d, w in np.concatenate((result.votes, result.test_votes)):
        assert np.all(moved[w > 0] <= np.abs(d[w > 0]) + 1e-12)
    after = mesh.points + result.motion
    assert (
        np.linalg.norm(after - truth, axis=1).mean()
        < np.linalg.norm(mesh.points - truth, axis=1).mean()
    )


@pytest.mark.parametrize("case", trial.CASES[1:])
def test_abstain(case):
    assert trial.score(348, case)[-1] == 0


@pytest.mark.parametrize("delta", [(0, 0.25, 0), (0, 0, 1.8)])
def test_small_registration_shifts(delta):
    mesh, _, slabs = trial.phantom(348, "exact_prior")
    shifted = []
    for s in slabs:
        m = s.image.affine.copy()
        m[:3, 3] += delta
        shifted.append(elastic.Slab.prepare(Volume(s.image.data, m), s.thickness))
    result = propose(mesh, shifted)
    assert result.registration_veto
    assert not result.motion.any()


def test_reindexed_scaled_copy_is_one_vote():
    mesh, _, slabs = trial.phantom(348, "clean")
    s = slabs[0]
    axes = [1, 0, 2, 3]
    affine = s.image.affine[:, axes].copy()
    affine[:3, 3] += affine[:3, 2] * (s.image.shape[2] - 1)
    affine[:3, 2] *= -1
    copy = Volume(550 - 2 * s.image.data.swapaxes(0, 1)[:, :, ::-1], affine)
    for other in (s, elastic.Slab.prepare(copy, s.thickness)):
        with pytest.raises(ValueError, match="Repeated"):
            propose(mesh, [s, other])


def test_rigid_equivariance_and_permutation():
    mesh, _, slabs = trial.phantom(188, "clean")
    result = propose(mesh, slabs)
    r = np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]])
    t = np.array([28.75, 0.625, 37.8125])
    rotated = TriangleMesh(mesh.points @ r.T + t, mesh.triangles)
    images = []
    for s in slabs:
        matrix = s.image.affine.copy()
        matrix[:3] = r @ matrix[:3]
        matrix[:3, 3] += t
        volume = Volume(s.image.data.swapaxes(0, 1), matrix[:, [1, 0, 2, 3]])
        images.append(elastic.Slab.prepare(volume, s.thickness))
    result2 = propose(rotated, images)
    assert result.motion.any()
    np.testing.assert_allclose(result.motion @ r.T, result2.motion, atol=1e-10)


def test_ambiguous_long_axis_freezes_component():
    mesh = box((0, 0, 0), (20, 20, 20))
    _, frozen = fit.longitudinal(mesh, elastic.graph(mesh))
    assert frozen.all()


def test_review_can_veto_or_limit_but_never_supply_a_second_vote():
    def vote(d, w):
        return elastic.Evidence(np.asarray(d), np.asarray(w))

    a = vote([0.6] * 4, [1] * 4)
    b = vote([0.6] * 4, [1, 1, 0, 1])
    c = vote([-0.3, 0.3, 0.6, 0.0], [1, 1, 1, 0])
    _, _, cap = fit.agreement([a, b], [c])
    np.testing.assert_allclose(cap, [0, 0.3, 0, fit.BOUND - 0.001])


def test_card_pixel_centres_match_registered_frame():
    mesh, _, slabs = trial.phantom(43, "clean")
    for s in slabs:
        image = s.image
        pixels, corners, meta = local.reference_card(mesh, image, s.thickness)
        x, y = meta["begin"]
        a, b = meta["end"]
        k = meta["plane"]
        lo, hi = meta["window"]
        expected = (image.data[x:a, y:b, k].T.astype(float) - lo) / (hi - lo)
        np.testing.assert_array_equal(pixels, np.clip(expected, 0, 1).astype("f"))
        review.check_card(image, meta, pixels, corners)
        with pytest.raises(ValueError, match="Changed source"):
            review.check_card(image, meta, pixels, np.roll(corners, 1, axis=0))
        with pytest.raises(ValueError, match="Changed source"):
            review.check_card(image, meta, 1 - pixels, corners)
        c0, c1, _, c3 = np.array(corners) * 1000
        h, w = pixels.shape
        first = c0 + (c1 - c0) / (2 * w) + (c3 - c0) / (2 * h)
        np.testing.assert_allclose(image.patient_to_index(first), [x, y, k], atol=1e-10)
        assert local.reference_card(box((700, 650, 405), (10, 8, 4)), image, s.thickness) is None


def test_candidate_and_exported_motion_agree():
    mesh, _, slabs = trial.phantom(212, "clean")
    before = local.exported_precision(mesh)
    p = propose(before, slabs)
    after = local.exported_precision(TriangleMesh(before.points + p.motion, mesh.triangles))
    selection = {
        "factor": 1,
        "edit": local.reconstruct.check_preserved_edit(before, after, p.allowed, fit.BOUND),
    }
    fields = {
        "applied": after.points - before.points,
        "locked": p.locked,
        "allowed": p.allowed,
        "proposed": p.motion,
    }
    assert "adjusted" in review.decision(selection)
    review.check_field(before, after, selection, fields)
    fields["applied"][0] += 0.001
    with pytest.raises(ValueError, match="adjustments"):
        review.check_field(before, after, selection, fields)


def test_mask_and_contact_checks_apply_to_identity():
    labels = np.zeros((24, 24, 24), np.uint8)
    labels[5:15, 5:15, 5:15] = 1
    volume = Volume(labels, np.eye(4))
    mesh = local.exported_precision(box((9.5,) * 3, (10,) * 3))
    frozen = np.ones(len(mesh.points), bool)
    empty = np.empty((0, 2, len(frozen)))
    p = fit.Proposal(np.zeros_like(mesh.points), ~frozen, frozen, empty, empty, False)
    original, report = local.select(mesh, p, volume, 1, {})
    assert "unchanged" in review.decision(report)
    np.testing.assert_array_equal(original.points, mesh.points)
    with pytest.raises(ValueError, match="contacts"):
        local.select(mesh, p, volume, 1, {"crossing": box((12, 10, 10), (8,) * 3)})
    with pytest.raises(ValueError, match="round trip"):
        local.select(mesh, p, Volume(np.roll(labels, 4, axis=2), np.eye(4)), 1, {})


def test_job_requires_reopen_and_bound_inputs(tmp_path):
    mesh, _, slabs = trial.phantom(211, "clean")
    s = slabs[0]
    card = local.reference_card(mesh, s.image, s.thickness)
    folder = tmp_path / "synthetic"
    digest = local.prepare(folder, local.exported_precision(mesh), "1" * 64, [card], {}, [], {})
    nodes, meta = local.read_glb(folder / "model.glb")
    assert nodes[local.CORD].extras["partial"] and not meta["measured"]
    with pytest.raises(ValueError, match="Missing Blender"):
        local.verify_job(folder, digest, 1)
    # Simulated marker and scene only exercise the receipt checker.
    (folder / "checked").touch()
    path = folder / "scene.blend"
    path.write_bytes(b"synthetic")
    write_sidecar(path)
    assert local.verify_job(folder, digest, 1) == sha256_file(path)
    (folder / "card0.npy").write_bytes(b"replaced")
    with pytest.raises(HashMismatch):
        local.verify_job(folder, digest, 1)


def test_checked_benchmark_matches_sources():
    folder = Path(__file__).resolve().parent
    report = json.loads((folder / "support-results/cord.json").read_text())
    for name, digest in report["sha256"].items():
        assert digest == sha256_file(folder / name)
    assert report["seeds"] == list(trial.SEEDS)
    for case in trial.CASES:
        key = "better" if case == "clean" else "unchanged"
        assert report["cases"][case][key] == len(trial.SEEDS)
