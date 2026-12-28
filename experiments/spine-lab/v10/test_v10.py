"""Synthetic geometry, fusion, common-plane scoring and freeze checks."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import choose10 as choose
import fusion10 as fusion
from compare9 import frozen

from trasluz.core.volume import Volume
from trasluz.mesh.surface import TriangleMesh
from trasluz.simulate.shapes import ball, box


@pytest.fixture
def sphere():
    ref = ball([1, 2, 3], 10, n=12)
    fields = np.repeat([[0.1], [1.0], [0.0], [3.0]], len(ref.points), axis=1)
    return ref, fields


def shifted(ref, shift):
    return TriangleMesh(ref.points + ref.point_normals() * shift, ref.triangles)


def test_correspondence_checks_indices_and_physical_frame(sphere):
    ref, _ = sphere
    delta = fusion.compatible(ref, shifted(ref, 0.3))
    np.testing.assert_allclose(np.linalg.norm(delta, axis=1), 0.3)
    with pytest.raises(ValueError, match="Index mismatch"):
        fusion.compatible(ref, TriangleMesh(ref.points, ref.triangles[::-1]))
    with pytest.raises(ValueError, match="Reference frame"):
        fusion.compatible(ref, TriangleMesh(ref.points + [0, 0, 2.1], ref.triangles))


def test_distinct_histories_vote_once_and_opposing_evidence_vetoes_pull(sphere):
    ref, fields = sphere
    ones = np.ones(len(ref.points))
    offsets = {"v1": ones * 0.12, "v2": ones * 0.12, "v3": ones * 0.08, "v9": -ones * 0.01}
    trend, local, count = fusion.robust_field(ref, offsets, fields)
    assert count == 3
    np.testing.assert_allclose(trend, 0.08)
    assert np.all((offsets["v9"] < local) & (local < trend))
    fields[0] *= -1
    _, opposed, _ = fusion.robust_field(ref, offsets, fields)
    np.testing.assert_allclose(opposed, offsets["v9"])


def test_guarded_alternatives_keep_pins_and_bound_movement(sphere):
    ref, fields = sphere
    fields[2, 0] = 1  # Conflicting observations.
    fields[3, 1] = 0  # Contact with a protected surface.
    large = shifted(ref, 1.5)
    trials, details = fusion.proposals(
        ref, {"v1": large, "v2": large, "v8": ref, "v9": ref}, fields
    )
    assert "v1" in trials and "v8" in trials and "v2" not in trials
    assert details["distinct_fields"] == 2
    assert details["trials"]["v1"]["moved"] > 0
    for candidate in trials.values():
        np.testing.assert_array_equal(candidate.triangles, ref.triangles)
        np.testing.assert_array_equal(candidate.points[:2], ref.points[:2])
        assert np.linalg.norm(candidate.points - ref.points, axis=1).max() <= fusion.LIMIT + 1e-9
    fields[1] = 0
    trials, _ = fusion.proposals(ref, {"v1": large, "v8": ref, "v9": ref}, fields)
    assert set(trials) == {"v8"}


def test_replay_does_not_taper_twice_or_accept_invalid_history(sphere):
    ref, fields = sphere
    fields[3] = 1.0
    models = {"v8": ref, "v9": shifted(ref, 0.01), "fair": shifted(ref, -0.01)}
    trials, details = fusion.proposals(ref, models, fields)
    assert details["distinct_fields"] == 2  # The fairing variant has no extra vote.
    for tag in ("v9", "fair"):
        np.testing.assert_array_equal(trials[tag].points, models[tag].points)
    with pytest.raises(ValueError, match="Unable to replay"):
        fusion.proposals(ref, {**models, "v9": shifted(ref, 0.5)}, fields)
    fields[2, 0] = 1
    with pytest.raises(ValueError, match="Protected movement"):
        fusion.proposals(ref, models, fields)


def test_plane_partition_includes_each_slice_once():
    a, b = (set(choose.slices(11, phase)) for phase in (0, 1))
    assert not a & b
    assert a | b == set(range(11))
    with pytest.raises(ValueError):
        choose.slices(11, 2)


@pytest.fixture
def phantom():
    data = np.zeros((56, 56, 9))
    data[16:40, 16:40, :] = 1
    image = Volume(data, np.diag([0.5, 0.5, 2, 1]))
    center = [13.75, 13.75, 8]
    displaced = box(center, [15, 15, 18])
    aligned = box(center, [12, 12, 12.8])
    return image, displaced, aligned


def test_real_profiles_match_all_depths_on_anisotropic_grid(phantom):
    image, displaced, aligned = phantom
    views = {
        "v8": {"piece": displaced, "absent": displaced},
        "local": {"piece": aligned, "absent": box([14, 14, 50], [12, 12, 12])},
    }
    # End planes of the shorter box miss one of the two depth offsets.
    for phase, expected in [(0, [3, 5, 7]), (1, [4, 6])]:
        result = choose.measured(views, image, np.eye(4), 2.0, phase)
        assert set(result) == {"piece"}
        assert result["piece"]["slices"] == expected
        values = result["piece"]["values"]
        for fit, control in zip(values["local"], values["v8"], strict=True):
            assert fit[0] > 0 > control[0]
            assert fit[1] == pytest.approx(48 * len(expected))


def test_axial_stacks_share_one_vote_and_incomplete_scores_fail_closed():
    changes = {"t1": [1, 1, 1], "stir": [1, 1, 1], "ax1": [-1, -1, -1]}
    score = choose.summarize(changes)
    assert score["votes"] == 2
    assert score["center_pp"] == pytest.approx(1 / 3)
    assert choose.summarize({**changes, "ax2": changes["ax1"]}) == score
    assert choose.summarize({"t1": changes["t1"], "ax1": changes["ax1"]}) is None
    with pytest.raises(ValueError):
        choose.summarize({**changes, "stir": [1, np.nan, 1]})


def test_selection_rejects_unstable_or_costly_candidates():
    gains = {
        "v8": [0, 0, 0],
        "rough": [1, 1, 1],
        "costly": [0.05, 0.05, 0.05],
        "unstable": [1, -0.6, -0.6],
        "off_center": [-0.1, 1, 1],
        "local": [0.04, 0.04, 0.04],
    }
    trials = {t: {"mean_mm": 0.01, "roughness_pct": 0.0} for t in gains}
    trials["rough"]["roughness_pct"] = 4.1
    trials["costly"]["mean_mm"] = 0.15
    values = {t: [[v + 2, 30] for v in row] for t, row in gains.items()}
    series = {name: {"piece": {"values": values}} for name in ("t1", "stir")}
    result = choose.select_one({"trials": trials}, series, "piece")
    assert result["source"] == "local"
    assert set(result["eligible_pp"]) == {"v8", "local"}
    del series["t1"]
    assert choose.select_one({"trials": trials}, series, "piece")["source"] == "v8"


def write_plan(root, frames):
    manifest = root / "round7/manifest.json"
    manifest.parent.mkdir()
    fusion.write(manifest, {})
    signal = root / "round8/signal.json"
    signal.parent.mkdir()
    fusion.write(
        signal,
        {
            "parent": fusion.verify_sidecar(manifest),
            "frames": [{"key": key, "thickness": t} for key, t in frames],
        },
    )


@pytest.mark.parametrize(
    "frames",
    [
        [],
        [("t1", 2), ("stir", 2)],
        [("t1", 2), ("stir", 2), ("ax1", 0)],
        [("t1", 2), ("stir", 2), ("ax1", 2), ("ax1", 3)],
    ],
)
def test_plan_rejects_missing_stacks_and_invalid_thickness(tmp_path, frames):
    write_plan(tmp_path, frames)
    with pytest.raises(ValueError):
        choose.planned(tmp_path)


@pytest.fixture
def selected(tmp_path, monkeypatch, phantom):
    image, displaced, aligned = phantom
    write_plan(tmp_path, [("t1", 2), ("stir", 2), ("ax1", 2)])
    old, nine, out = tmp_path / "round7", tmp_path / "round9", tmp_path / "out"
    nine.mkdir()
    out.mkdir()
    key = "vertebrae_example"
    keys = [key, "intervertebral_disc_example"]
    models = {"v8": dict.fromkeys(keys, displaced), "local": dict.fromkeys(keys, aligned)}
    fusion.save(old / "v7.npz", models["v8"])
    fusion.save(old / "combined.npz", {**models["v8"], "context": ball([40] * 3, 5, n=8)})
    source = {
        "v5": fusion.save(old / "v5.npz", models["v8"]),
        "v9": fusion.save(nine / "hybrid.npz", models["v8"]),
    }
    fusion.write(nine / "manifest.json", {"files": source})
    trials = {tag: {"roughness_pct": 0, "mean_mm": 0.01} for tag in models}
    meta = {
        "parent": fusion.verify_sidecar(nine / "manifest.json"),
        "details": {k: {"trials": trials} for k in keys},
        "source_sha256": source,
        "candidates": {t: fusion.save(out / f"candidate_{t}.npz", m) for t, m in models.items()},
    }
    fusion.write(out / "pool.json", meta)
    monkeypatch.setattr(choose, "parent", lambda data: old)
    monkeypatch.setattr(
        choose, "registered", lambda base, names: [(n, image, np.eye(4)) for n in names]
    )
    choose.choose(tmp_path, out)
    return out


def test_audit_checks_reserved_slices_and_detects_overlap(tmp_path, selected, monkeypatch):
    choose.validate(tmp_path, selected)
    audit = fusion.verified(selected / "validation.json")
    assert audit["decision"] == "review"
    for rows in audit["series"].values():
        assert all(row["slices"] == [4, 6] for row in rows.values())
    monkeypatch.setattr(choose, "slices", lambda n, phase: range(0, n, 2))
    with pytest.raises(ValueError, match="overlap"):
        choose.validate(tmp_path, selected)


def test_frozen_model_preserves_context_and_rejects_replaced_geometry(tmp_path, selected, phantom):
    _, displaced, aligned = phantom
    out = selected
    key = "vertebrae_example"
    np.testing.assert_array_equal(frozen(out)[key].points, aligned.points)
    merged = fusion.read(out / "combined.npz")
    original = fusion.read(tmp_path / "round7/combined.npz")
    np.testing.assert_array_equal(merged["context"].points, original["context"].points)
    np.testing.assert_array_equal(merged[key].points, aligned.points)
    # A replacement with its own valid sidecar still breaks the frozen selection.
    replacement = tmp_path / "replacement.npz"
    fusion.save(replacement, {key: displaced})
    for suffix in ("", ".sha256"):
        Path(str(replacement) + suffix).replace(out / ("fusion.npz" + suffix))
    with pytest.raises(ValueError, match="Previous selection changed"):
        frozen(out)
