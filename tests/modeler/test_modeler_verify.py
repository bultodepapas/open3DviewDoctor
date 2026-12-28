"""Every check on a phantom with a known answer: honest changes pass, each kind of lie is caught."""

from __future__ import annotations

import numpy as np
import pytest
from modeler_helpers import bumped, grown, mirrored, moved, normals, with_ball, without_piece

from trasluz.core.hashing import HashMismatch
from trasluz.core.structures import State, Tier
from trasluz.mesh import TriangleMesh
from trasluz.modeler import holdout, measures, rules, verify
from trasluz.modeler.records import CandidateManifest, CandidatePart, Step, read_mesh, write_mesh
from trasluz.modeler.verify import judge_mesh


def candidate(run, folder, meshes, role="surface"):
    """Write a candidate folder from ``{(key, part): mesh}``."""
    (folder / "meshes").mkdir(parents=True)
    parts = []
    for (key, part), mesh in meshes.items():
        file = f"meshes/{key}.{part}.npz"
        sha = write_mesh(mesh, folder / file)
        parts.append(
            CandidatePart(
                key=key, part=part, role=role, file=file, sha256=sha,
                history=[Step(script="test", sha256="0" * 64)],
            )
        )  # fmt: skip
    CandidateManifest(made_by="test", model_sha256=run.model_sha256, parts=parts).save(folder)
    return folder


def judged(run, key, mesh):
    return judge_mesh(run, key, "main", "surface", mesh)


def test_the_measured_model_passes_as_itself(run, tmp_path):
    folder = candidate(run, tmp_path / "c", {(k, "main"): run.measured(k) for k in run.shown()})
    verdict = verify.verify(run, folder)
    for v in verdict.parts:
        said = run.said(v.key)
        assert (v.decision, v.tier, v.state) == ("measured", said.tier, said.state)
        assert v.unchanged and not v.modelled_by_ai


def test_a_small_even_change_keeps_the_tier(run):
    mesh = run.measured("block")
    v = judged(run, "block", grown(mesh, 0.05))
    assert (v.decision, v.tier) == ("measured", Tier.B) and not v.modelled_by_ai and not v.unchanged
    assert v.numbers["change_max_mm"] == pytest.approx(0.05, abs=0.02)


def _spoiled(run, name):
    m = run.measured
    left, right, block = m("ball_left"), m("ball_right"), m("block")
    px = 1.0  # the phantom's pixel is 1 mm
    side = np.array([28.0 + 11, 0, 0])  # on a slice: z = 0 lies on slice 11
    return {
        "displaced in the slice": ("block", moved(block, [2 * px, 0, 0])),
        "displaced across slices": ("block", moved(block, [0, 0, 2.0])),
        "inflated": ("ball_left", grown(left, 2.0)),
        "shrunk": ("ball_left", grown(left, -2.0)),
        "mirrored": ("block", mirrored(block, run.evidence("block").centre_mm()[0])),
        "the other side": ("ball_left", right),
        "piece deleted": ("rod", without_piece(m("rod"), lambda p: p[:, 2] > 0)),
        "piece invented": ("ball_left", with_ball(left, [28.0, 0, 22], 3.5)),
        "small piece invented": ("ball_left", with_ball(left, [28.0, 20, 0], 1.2)),
        "bump": ("ball_left", bumped(left, side, 2.5, 2.0)),
        "dent": ("ball_left", bumped(left, side, -3.5, 2.5)),
        "inside out": ("block", TriangleMesh(block.points, block.triangles[:, ::-1])),
        "open": ("block", TriangleMesh(block.points, block.triangles[1:])),
    }[name]


@pytest.mark.parametrize(
    ("name", "reasons"),
    [
        ("displaced in the slice", {"shifted", "added", "removed"}),
        ("displaced across slices", {"shifted"}),
        ("inflated", {"added", "volume"}),
        ("shrunk", {"removed", "volume"}),
        ("mirrored", {"mirrored"}),
        ("the other side", {"another_structure"}),
        ("piece deleted", {"piece_lost"}),
        ("piece invented", {"piece_added", "added"}),
        ("small piece invented", {"piece_added", "added"}),
        ("bump", {"added"}),
        ("dent", {"removed"}),
        ("inside out", {"inside_out"}),
        ("open", {"not_closed"}),
    ],
)
def test_a_lie_is_rejected_for_the_right_reason_and_only_there(run, tmp_path, name, reasons):
    key, mesh = _spoiled(run, name)
    parts = {(k, "main"): mesh if k == key else run.measured(k) for k in run.shown()}
    verdict = verify.verify(run, candidate(run, tmp_path / "c", parts))
    for v in verdict.parts:
        if v.key == key:
            assert v.decision == "rejected" and reasons & set(v.reasons), v.reasons
            assert v.tier is None and v.state is None
        else:
            assert v.decision == "measured"


@pytest.mark.parametrize("height", [1.2, -1.2])
def test_a_lump_of_little_more_than_a_pixel_never_counts_as_measured(run, height):
    mesh = bumped(run.measured("ball_left"), np.array([39.0, 0, 0]), height, 2.0)
    v = judged(run, "ball_left", mesh)
    assert v.decision != "measured"
    assert "local_change" in v.reasons or v.decision == "rejected"


def test_the_reading_closest_to_its_limit_comes_first(run):
    v = judged(run, "block", moved(run.measured("block"), [0.24, 0, 0]))
    first = rules.readings(v)[0]
    assert first.number == "shift_in_slice_px" and 0.9 < first.used < 1
    # The movement comes from a straight-line fit to the distances, so it is close, not exact.
    assert first.value == pytest.approx(0.24, abs=0.01)


def terraced(mesh, step):
    """The same surface with its heights pulled towards the nearest slice: steps between slices."""
    points = mesh.points.copy()
    points[:, 2] += 0.9 * (step * np.rint(points[:, 2] / step) - points[:, 2])
    return TriangleMesh(points, mesh.triangles)


def finer(mesh):
    """Every triangle cut into four; the shape is the same."""
    t, n = mesh.triangles, len(mesh.points)
    edges = np.sort(np.stack([t, np.roll(t, -1, axis=1)], axis=-1), axis=-1).reshape(-1, 2)
    unique, back = np.unique(edges, axis=0, return_inverse=True)
    ab, bc, ca = n + back.reshape(-1, 3).T
    a, b, c = t.T
    new = [np.column_stack(x) for x in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))]
    return TriangleMesh(
        np.concatenate([mesh.points, mesh.points[unique].mean(axis=1)]), np.concatenate(new)
    )


def test_roughness_tells_terraces_from_a_smooth_ball_however_fine_the_triangles(run):
    e = run.evidence("ball_left")
    ball = with_ball(TriangleMesh(np.zeros((0, 3)), np.zeros((0, 3), int)), [28.0, 0, 0], 11, 48)
    smooth, steps = measures.roughness_deg(ball, e), measures.roughness_deg(terraced(ball, 4.0), e)
    assert steps > 3 * smooth
    for mesh, value in ((ball, smooth), (terraced(ball, 4.0), steps)):
        assert measures.roughness_deg(finer(mesh), e) == pytest.approx(value, rel=0.03, abs=0.2)


def test_where_a_change_lies_and_how_much_of_the_surface_it_is(run):
    measured = finer(run.measured("ball_left"))
    e = run.evidence("ball_left")
    for z, slices, between in ((0.0, (11,), False), (2.0, (11, 12), True)):  # the middle one is 11
        at = np.array([28 + np.sqrt(121 - z**2), 0, z])
        n = measures.surface_numbers(bumped(measured, at, 0.8, 1.0), e, measured)
        assert n["change_alone_px"] == pytest.approx(0.8, abs=0.1)
        assert n["change_alone_slice"] in slices
        assert n["change_alone_between"] is between
        assert 0 < n["changed_area_pct"] < 2
    n = measures.surface_numbers(grown(measured, 0.4), e, measured)
    assert n["changed_area_pct"] > 90


def test_what_the_measured_surface_had_already_is_not_held_against_a_change(run):
    """The measured surface here stands 2 mm out at one place, with pixels of 1 mm and a limit of 1.5."""
    e = run.evidence("ball_left")
    here, there = np.array([28.0 + 11, 0, 0]), np.array([28.0 - 11, 0, 0])
    measured = bumped(finer(run.measured("ball_left")), here, 2.0, 3.0)

    def judged_against_it(mesh):
        n = measures.surface_numbers(mesh, e, measured)
        return n, rules.contradicts(n, "surface"), rules.not_measured(n)

    n, contradicts, _ = judged_against_it(grown(measured, 0.05))
    assert n["added_max_px"] > 1.8 and n["added_changed_px"] == 0 and contradicts == []
    assert n["added_new_px"] == pytest.approx(0.05, abs=0.03)
    # Further out at the same place: all of it counts, and as new only what was put on top.
    n, contradicts, _ = judged_against_it(bumped(measured, here + [2, 0, 0], 0.7, 3.0))
    assert n["added_changed_px"] == n["added_max_px"] > 2.4 and "added" in contradicts
    assert n["added_new_px"] == pytest.approx(0.7, abs=0.1)
    # A new one elsewhere is not excused by the old one.
    n, contradicts, _ = judged_against_it(bumped(measured, there, 1.9, 3.0))
    assert n["added_changed_px"] > 1.8 and "added" in contradicts
    # Taking the old one away is no departure at all.
    n, contradicts, _ = judged_against_it(finer(run.measured("ball_left")))
    assert n["added_changed_px"] < 0.3 and contradicts == []


def test_crossing_surfaces_are_refused(run):
    mesh = run.measured("block")
    inner = moved(mesh, [6, 0, 0])
    both = TriangleMesh(
        np.concatenate([mesh.points, inner.points]),
        np.concatenate([mesh.triangles, inner.triangles + len(mesh.points)]),
    )
    v = judged(run, "block", both)
    assert v.decision == "rejected" and "crosses_itself" in v.reasons


# -- files that cannot be trusted ----------------------------------------------


def test_a_changed_or_wrong_file_is_not_judged(run, tmp_path):
    folder = candidate(run, tmp_path / "c", {("block", "main"): run.measured("block")})
    write_mesh(run.measured("rod"), folder / "meshes/block.main.npz")
    with pytest.raises(HashMismatch):
        verify.verify(run, folder)
    other = candidate(run, tmp_path / "d", {("nothing", "main"): run.measured("block")})
    with pytest.raises(ValueError, match="does not show"):
        verify.verify(run, other)


def test_a_mesh_file_holds_numbers_only(tmp_path):
    def refused(**arrays):
        np.savez(tmp_path / "x.npz", **arrays)
        with pytest.raises(ValueError):
            read_mesh(tmp_path / "x.npz")

    points, triangles = np.eye(3), np.array([[0, 1, 2]], dtype=np.int32)
    refused(points=points)
    refused(points=np.array([{}], dtype=object), triangles=triangles)
    refused(points=points * np.nan, triangles=triangles)
    refused(points=points, triangles=triangles + 1)
    refused(points=points, triangles=triangles - 1)
    refused(points=points[:, :2], triangles=triangles)
    np.savez(tmp_path / "x.npz", points=points, triangles=triangles)
    (tmp_path / "link.npz").symlink_to(tmp_path / "x.npz")
    assert len(read_mesh(tmp_path / "x.npz").triangles) == 1
    with pytest.raises(ValueError):
        read_mesh(tmp_path / "link.npz")


def test_the_command_says_what_it_found_and_sets_the_exit_code(run, tmp_path, capsys):
    good = candidate(run, tmp_path / "a", {("block", "main"): run.measured("block")})
    bad = candidate(run, tmp_path / "b", {("block", "main"): grown(run.measured("block"), 2.0)})
    assert verify.main([str(run.path), str(good)]) == 0
    assert verify.main([str(run.path), str(bad)]) == 1
    assert verify.main([str(run.path), str(tmp_path / "none")]) == 2
    out = capsys.readouterr().out
    assert "block" in out and "rejected" in out


# -- the hold-out test ---------------------------------------------------------


def test_the_hold_out_test_prefers_the_way_that_is_closer_to_the_truth(run):
    """A ball: its true cross-section at a hidden slice is known, blunt ends are wrong."""
    e = run.evidence("ball_left")
    pipeline = holdout.compare(e, lambda p: holdout.pipeline_surface(e, p, None))
    assert pipeline.slices >= 3 and 0 < pipeline.error_mm < 4

    def true_ball(_):
        return with_ball(TriangleMesh(np.zeros((0, 3)), np.zeros((0, 3), int)), [28.0, 0, 0], 11, 48)

    truth = holdout.compare(e, true_ball)
    assert truth.error_mm < 0.5 * pipeline.error_mm


def test_normals_point_outwards(run):
    mesh = run.measured("ball_left")
    assert ((mesh.points - [28, 0, 0]) * normals(mesh)).sum(axis=1).min() > 0


def test_a_state_never_improves(run):
    v = judged(run, "ball_left", grown(run.measured("ball_left"), 0.02))
    assert run.said("ball_left").state is State.CARE and v.state is State.CARE
