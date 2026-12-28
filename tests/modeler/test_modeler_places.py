"""Where a check fails: the place holds the very number of the verdict, and it can be looked at."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from modeler_helpers import bumped, mirrored, moved, with_ball, without_piece
from test_modeler_looking import as_personal, look, modeller, place  # noqa: F401
from test_modeler_portrait import _handed_in, orders, reason  # noqa: F401 - a fixture

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from tools_helpers import OPEN, code, ok

from trasluz.core.volume import Volume
from trasluz.modeler.eyes import Eyes
from trasluz.modeler.places import PLACED, worst_place
from trasluz.modeler.records import HeldOut, Step
from trasluz.modeler.rules import checks, readings
from trasluz.modeler.verify import judge_mesh
from trasluz.modeler.workspace import NOT_KEPT, Modelling

TOP = np.array([12.0, -20.0, 2.0])


def judged(run, mesh, key="block", part="main", role="surface"):
    return judge_mesh(run, key, part, role, mesh)


@pytest.mark.parametrize(
    ("change", "check"),
    [
        (lambda m: bumped(m, TOP, 6, 3), "added_changed_px"),
        (lambda m: bumped(m, np.array([0, -28, 0.0]), -6, 3), "removed_changed_px"),
        (lambda m: moved(m, (4, 0, 0)), "added_changed_px"),
    ],
)
def test_every_place_holds_the_number_of_the_verdict(run, change, check):
    mesh = change(run.measured("block"))
    verdict = judged(run, mesh)
    found = [
        (r, worst_place(run, "surface", mesh, verdict, r.number))
        for r in readings(verdict) if r.number in PLACED
    ]  # fmt: skip
    assert len(found) >= 8
    for r, at in found:
        if at is not None:
            assert at.value == pytest.approx(r.value, abs=1e-6), r.number
    worst = worst_place(run, "surface", mesh, verdict)
    assert (worst.check, worst.over, worst.limit) == (check, True, 1.5)


def test_the_places_of_a_surface_that_hidden_slices_speak_for(run):
    """The same lump, on a shape that the library filled from a reference: the other limits apply."""
    mesh, known = bumped(run.measured("block"), TOP, 6, 3), HeldOut(error_mm=0.1, pipeline_error_mm=0.2)
    steps = [Step(script="fit_reference", sha256="0" * 64)]
    verdict = judge_mesh(run, "block", "main", "surface", mesh, history=steps, held_out=known)
    assert verdict.decision == "rejected" and "far_from_measured_model" in verdict.reasons
    numbers = {r.number for r in readings(verdict)}
    assert {"outline_max_px", "ends_added_px", "ends_removed_px", "ends_alone_px"} <= numbers <= set(PLACED) | {
        "volume_change_pct", "voxel_change_pct", "shift_in_slice_px", "shift_across_mm", "label_p95_voxels",
        "label_max_voxels", "outline_p95_px",
    }  # fmt: skip
    for r in readings(verdict):
        at = worst_place(run, "surface", mesh, verdict, r.number)
        if at is not None:
            assert at.value == pytest.approx(r.value, abs=1e-6), r.number
    assert worst_place(run, "surface", mesh, verdict).over


def test_the_place_is_where_the_shape_was_spoilt(run):
    mesh = bumped(run.measured("block"), TOP, 6, 3)
    worst = worst_place(run, "surface", mesh, judged(run, mesh))
    assert np.linalg.norm(worst.point - (18, -20, 2)) < 2


def test_what_speaks_of_the_whole_shape_is_named_and_has_no_place(run):
    mesh = moved(run.measured("block"), (4, 0, 0))
    verdict = judged(run, mesh)
    assert "shift_in_slice_px" in worst_place(run, "surface", mesh, verdict).without_a_place
    assert worst_place(run, "surface", mesh, verdict, "shift_in_slice_px") is None
    assert worst_place(run, "surface", mesh, verdict, "no_such_number") is None


def test_an_open_or_a_crossing_surface_has_a_place_too(run):
    whole = run.measured("block")
    cut = without_piece(whole, lambda p: p[:, 2] < 12)
    worst = worst_place(run, "surface", cut, judged(run, cut))
    assert worst.check == "not_closed" and abs(worst.point[2] - 12) < 3
    ball = with_ball(whole, np.array([12.0, -20, 0]), 5)
    verdict = judged(run, ball)
    assert "crosses_itself" in verdict.reasons
    worst = worst_place(run, "surface", ball, verdict)
    assert worst.check == "crosses_itself" and np.linalg.norm(worst.point - (12, -20, 0)) < 7


def test_the_place_of_a_part_beyond_the_scan(run):
    far = moved(run.measured("block"), (22, 40, 60))
    for role in ("ghost", "completion"):
        verdict = judged(run, far, "tube", "end", role)
        assert verdict.decision == "rejected"
        for r in readings(verdict):
            at = worst_place(run, role, far, verdict, r.number)
            if r.number in PLACED and r.value and at is not None:
                assert at.value == pytest.approx(r.value, abs=1e-6), r.number
    assert {c.number for role in ("ghost", "completion") for c in checks(verdict.numbers, role)} <= set(PLACED)


# -- the picture --------------------------------------------------------------------


def spot(run, mesh, scan, eyes=None):
    verdict = judged(run, mesh)
    at = worst_place(run, "surface", mesh, verdict)
    return (eyes or Eyes(run)).spot({"s1": (mesh, "block", "surface")}, at, scan=scan, refused=True)


def test_the_spot_holds_the_scan_only_if_it_may_and_only_on_a_slice(run):
    """The strict form: without leave another scan under the same labels gives the same picture."""
    other = Eyes(run)
    v = other.one(None)
    noise = np.random.default_rng(0).integers(0, 900, v.volume.shape).astype(np.float32)
    v.__dict__["volume"] = Volume(noise, v.volume.affine)
    dent = bumped(run.measured("block"), np.array([0, -28, 0.0]), -6, 3)
    lump = bumped(run.measured("block"), TOP, 6, 3)
    for mesh, scan, holds in ((dent, True, True), (dent, False, False), (lump, True, False)):
        ours, rows = spot(run, mesh, scan)
        theirs, _ = spot(run, mesh, scan, other)
        assert ours.holds_scan is ours.facts["scan_shown"] is holds
        assert np.array_equal(ours.rgb, theirs.rgb) is not holds
        assert rows[0]["slice"] == ours.facts["slice"] == 11
        assert ours.facts["place_lies"] == ("on_this_slice" if mesh is dent else "between_slices")
    assert ours.facts["between"] == [11, 12] and ours.facts["value"] > 5


def test_a_mirror_image_is_shown_from_a_side_that_sees_it(run):
    whole = run.measured("block")
    picture, _ = spot(run, mirrored(whole, 0.0), False)
    assert picture.facts["in_3d_seen_from"] in ("front", "back", "left_side", "right_side", "head", "foot")


# -- through the tools ----------------------------------------------------------------


def workspace(r, space):
    from trasluz.tools import modelling

    folder = r.session.resolve("mw", space)
    key, name = folder.split("/")
    return r.context.workspace.run_dir(key) / modelling.FOLDER / name


def set_aside(r, space, mesh, structure="s1"):
    """The last result of a part as a step leaves it when the checks refuse it."""
    from trasluz.modeler.rundir import RunFolder

    folder = workspace(r, space)
    m = Modelling(folder, RunFolder(folder.parents[1] / "out"))
    spoilt = mesh(m.run.measured(m.key(structure)))
    verdict = judge_mesh(m.run, m.key(structure), "main", "surface", spoilt)
    m._set_aside(structure, "main", ("surface", spoilt, verdict))
    return verdict


def test_a_refused_shape_can_be_looked_at_and_nothing_else_uses_it(place):  # noqa: F811
    r, space, _ = modeller(place, "refused")
    assert reason(look(r, space, "slice", version="not_kept")) == "nothing_refused"
    verdict = set_aside(r, space, lambda m: moved(m, (4, 0, 0)))
    assert verdict.decision == "rejected"
    out = ok(look(r, space, "worst"))
    assert out["drawn"]["accepted"] is False and out["drawn"]["over_its_limit"] is True
    assert out["rows"][0]["outline_overlap_pct"] < 95
    asked = ok(look(r, space, "worst", check="removed_changed_px"))
    assert asked["drawn"]["check"] == "removed_changed_px"
    assert reason(look(r, space, "worst", check="volume_change_pct")) == "no_such_check"
    assert reason(look(r, space, "worst", ("s1", "s2"))) == "one_structure"
    for what in ("slice", "montage", "surface"):
        shown = ok(look(r, space, what, version="not_kept"))
        assert shown["drawn"]["accepted"] is False
        assert "accepted" not in ok(look(r, space, what))["drawn"]
    assert reason(look(r, space, "clay", version="not_kept")) in ("not_kept_not_in_3d", "no_blender")
    assert not ok(r.call("model_verify", {"workspace_id": space}))["parts"]
    # Taking the part back forgets it.
    ok(r.call("model_undo", {"workspace_id": space, "structure_id": "s1"}))
    assert not list((workspace(r, space) / NOT_KEPT).glob("s1.*"))
    assert ok(look(r, space, "worst"))["drawn"]["over_its_limit"] is False


def test_a_step_that_is_not_kept_is_set_aside_until_one_stays(place):  # noqa: F811
    r, space, _ = modeller(place, "aside")
    rebuild = [{"name": "rebuild", "parameters": {}}]
    tried = ok(r.call("model_apply", {
        "workspace_id": space, "structure_ids": ["s1"], "operations": [{"name": "tube", "parameters": {}}],
    }))["results"]  # fmt: skip
    aside = workspace(r, space) / NOT_KEPT
    assert tried[0]["kept"]["code"] != "kept"
    assert json.loads((aside / "s1.main.json").read_text())["verdict"]["decision"] == tried[0]["decision"]["code"]
    done = ok(r.call("model_apply", {"workspace_id": space, "structure_ids": ["s1"], "operations": rebuild,
                                     "keep_modelled": True}))["results"]  # fmt: skip
    assert done[0]["kept"]["code"] == "kept" and not list(aside.glob("s1.*"))


def test_a_persons_scan_stays_out_of_the_spot_without_consent(place):  # noqa: F811
    kept = (place.root / "workspace.json").read_text()
    try:
        for agreed in (False, True):
            r, space, _ = modeller(as_personal(place, agreed), f"spot-{int(agreed)}", data_classes=("personal",))
            set_aside(r, space, lambda m: bumped(m, m.points[0], -5, 3))
            ok(look(r, space, "worst"))
            out = ok(look(r, space, "worst"))
            assert out["drawn"]["scan_shown"] is False or agreed
            assert out["picture"]["code"] != "with_scan" or agreed
    finally:
        (place.root / "workspace.json").write_text(kept)


def test_an_added_part_is_drawn_with_its_structure(run, tmp_path, orders):  # noqa: F811
    from trasluz.tools import portrait

    m = Modelling.create(
        tmp_path / "w", run, {f"s{n}": k for n, k in enumerate(run.shown(), 1)}, made_by="t", opened_by="t"
    )
    ids = {k: i for i, k in m.state.ids.items()}
    whole = run.measured("tube")
    low = whole.points[:, 2].max()
    end = moved(run.measured("ball_left"), (-6, 22, low + 14))
    given = {ids["tube"]: (end, "tube", "ghost")}
    eyes = Eyes(run, {ids["tube"]: whole})
    alone, _ = Eyes(run).surface(given)
    both, _ = eyes.surface(given)
    assert both.facts["drawn_with_its_structure"] and "drawn_with_its_structure" not in alone.facts
    picture, rows = Eyes(run, {"s9": whole}).montage({"s9": (whole, "tube", "bridge")}, scan=False)
    assert {r["id"] for r in rows} == {"s9"} and not picture.holds_scan
    # In 3D both are lit and in the frame.
    candidate = _handed_in(run, tmp_path / "c", {("rod", "bridge1"): (_joint(run), "bridge")})
    portrait.portrait(m, candidate, {ids["rod"]: ("rod", "bridge1")}, look="lantern", side="front", close=True)
    assert set(orders[0]["focus"]) == set(orders[0]["close"]) == {"rod", "rod__bridge1"}


def _joint(run):
    ball = run.measured("ball_left")
    centre = (ball.points.min(axis=0) + ball.points.max(axis=0)) / 2
    return type(ball)((ball.points - centre) * [0.3, 0.3, 0.42] + [0, 14, 0], ball.triangles)


def test_every_answer_says_what_is_left_and_the_first_how_many_there_were(place):  # noqa: F811
    r, space, report = modeller(place, "count", max_pictures=3)
    assert ok(r.call("model_open", {"report_id": report}))["pictures_left"] == 3
    said = [ok(look(r, space)) for _ in range(4)]
    assert [s["pictures_left"] for s in said] == [2, 1, 0, 0]
    assert [s.get("picture_budget") for s in said] == [3, None, None, None]
    blind, space, report = modeller(place, "count-blind", sees=False)
    assert ok(look(blind, space)).get("pictures_left") is None
    assert ok(blind.call("model_open", {"report_id": report})).get("pictures_left") is None


def test_the_version_before_beside_the_one_now(place, orders, monkeypatch):  # noqa: F811
    from trasluz.tools import studio_run

    def render(path, timeout_s):
        job = json.loads(path.read_text())
        orders.append(job)
        out = Path(job["out_dir"])
        out.mkdir()
        name = f"{job['views'][0]}.png"
        (out / name).write_bytes(b"side by side")
        still = {"unchanged": True}
        (out / "render.json").write_text(json.dumps({
            "model_sha256": job["model_sha256"], "geometry": still, "scale_ends_at_mm": 1,
            "other_model_sha256": job["other_model_sha256"], "other_geometry": still, "distance": {},
            "pictures": [{"file": name, "letters": [], "scale_bar_mm": 10}],
        }))  # fmt: skip

    monkeypatch.setattr(studio_run, "render", render)
    r, space, _ = modeller(place, "rounds", preapproved=(*OPEN.preapproved, "model_submit"))
    assert reason(look(r, space, "changed", ())) == "nothing_changed"

    def rebuild(name):
        ok(r.call("model_apply", {"workspace_id": space, "structure_ids": [name], "keep_modelled": True,
                                  "operations": [{"name": "rebuild"}]}))  # fmt: skip

    rebuild("s1")
    first = ok(look(r, space, "changed", ()))
    assert first["drawn"]["changed"] == {"s1 main": "changed_from_measured"}
    assert first["drawn"]["compared_with"] == "the measured model"
    assert orders[-1]["titled"] == "before_and_now" and len(orders[-1]["close"]) == 1
    ok(r.call("model_submit", {"workspace_id": space}))
    assert reason(look(r, space, "changed", ())) == "nothing_changed"

    other, _, _ = modeller(place, "rounds-audit")
    found = ok(other.call("list_studies"))["studies"][0]["latest"]["report_id"]
    theirs = ok(other.call("audit_get", {"report_id": found}))["workspace_id"]
    ask = {"workspace_id": theirs, "structure_ids": [], "what": "changed", "side": "back_left"}
    assert ok(other.call("audit_look", ask))["drawn"]["compared_with"] == "the measured model"

    rebuild("s2")
    now = ok(look(r, space, "changed", ()))
    assert now["drawn"]["changed"] == {"s2 main": "changed_from_measured"}
    assert now["drawn"]["compared_with"] == "the version before"
    ok(r.call("model_submit", {"workspace_id": space}))
    ok(r.call("model_submit", {"workspace_id": space}))  # the auditor did not see the one between
    out = ok(other.call("audit_look", ask))
    assert out["drawn"]["changed"] == {"s2 main": "changed_from_measured"} and out["picture"]["code"] == "drawing_only"
    assert orders[-1]["views"] == ["posterior_left"] and "image" not in orders[-1]

    # The auditor's own way to the spot, and the version as a whole.
    worst = {"workspace_id": theirs, "structure_ids": ["s1"], "what": "worst"}
    assert ok(other.call("audit_look", worst))["drawn"]["check"]
    assert code(other.call("audit_look", worst | {"structure_ids": ["s3"]})) == "unknown_part"
    assert "other_model" in orders[-1]


def test_the_version_handed_in_as_a_whole(place, orders):  # noqa: F811
    r, space, _ = modeller(place, "whole", preapproved=(*OPEN.preapproved, "model_submit"))
    assert code(look(r, space, "atlas", (), version="handed_in")) == "nothing_submitted"
    ok(r.call("model_submit", {"workspace_id": space}))
    ok(look(r, space, "atlas", (), version="handed_in", side="left_side"))
    assert orders[-1]["look"] == "atlas" and orders[-1]["close"] == []
    assert reason(look(r, space, "lantern", ())) == "name_a_structure"
    assert reason(look(r, space, "slice", ())) == "name_a_structure"
