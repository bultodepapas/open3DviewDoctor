"""The studio's looks for the agents: what is ordered, what is refused, and what stays private.
The renderer is a stand-in; tests/studio/test_lab_render.py makes such pictures with Blender."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from modeler_helpers import moved
from test_modeler_looking import as_personal, look, modeller, place  # noqa: F401 - a fixture

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from tools_helpers import OPEN, code, ok

from trasluz.modeler.merge import AGENT_GLB
from trasluz.tools import portrait, studio_run

PNG = b"\x89PNG\r\n\x1a\nmade by the stand-in"


@pytest.fixture
def orders(monkeypatch):
    """A renderer that writes what the template would, and the jobs it was given."""
    jobs = []

    def render(path, timeout_s):
        job = json.loads(path.read_text())
        jobs.append(job | {"held": sorted(nodes(job["model"])), "timeout": timeout_s})
        out = Path(job["out_dir"])
        out.mkdir()
        (out / f"{job['views'][0]}.png").write_bytes(PNG)
        made = {"file": f"{job['views'][0]}.png", "letters": [{"letter": "L", "x": 0.5}], "scale_bar_mm": 20}
        record = {"model_sha256": job["model_sha256"], "geometry": {"unchanged": True}, "pictures": [made]}
        (out / "render.json").write_text(json.dumps(record))

    monkeypatch.setattr(studio_run, "find_blender", lambda: "blender")
    monkeypatch.setattr(studio_run, "render", render)
    return jobs


def nodes(glb):
    raw = Path(glb).read_bytes()
    size = int.from_bytes(raw[12:16], "little")
    return {n["name"]: n["extras"] for n in json.loads(raw[20 : 20 + size])["nodes"]}


def reason(answer):
    assert code(answer) == "no_look", answer
    return answer["error"]["details"]["reason"]["code"]


def test_a_look_in_3d_is_ordered_with_what_was_asked(place, orders):  # noqa: F811
    r, space, _ = modeller(place, "3d")
    out = ok(look(r, space, "lantern", ("s1", "s2"), side="back_left"))
    (job,) = orders
    assert (job["template"], job["look"], job["views"]) == ("look", "lantern", ["posterior_left"])
    assert job["focus"] == job["close"] and len(job["focus"]) == 2
    assert "image" not in job and job["timeout"] == portrait.TIMEOUT_S
    assert out["picture"]["code"] == "drawing_only" and out["rows"] == []
    assert out["drawn"]["glowing"] == ["s1", "s2"] and out["drawn"]["seen_from"] == "back_left"
    assert r.session.pictures == [PNG]
    ok(look(r, space, "clay", close=False))
    assert orders[1]["close"] == orders[1]["focus"] == []
    assert not Path(job["out_dir"]).exists()


def test_the_picture_is_of_the_parts_as_they_are_now(place, orders):  # noqa: F811
    r, space, _ = modeller(place, "now", preapproved=(*OPEN.preapproved, "model_submit"))
    ok(look(r, space, "clay"))
    measured = orders[0]["model_sha256"]
    ask = {"workspace_id": space, "structure_ids": ["s1"], "operations": [{"name": "rebuild"}]}
    ok(r.call("model_apply", ask))
    ok(look(r, space, "clay"))
    kept = ok(r.call("model_verify", {"workspace_id": space}))["parts"]
    assert (orders[1]["model_sha256"] != measured) == bool(kept)
    ok(look(r, space, "crystal"))
    assert orders[2]["model_sha256"] == orders[1]["model_sha256"]  # put together once
    # The very file that a person would get, so its marks are the same.
    ok(r.call("model_submit", {"workspace_id": space}))
    other, _, _ = modeller(place, "now-too")
    found = ok(other.call("list_studies"))["studies"][0]["latest"]["report_id"]
    theirs = ok(other.call("audit_get", {"report_id": found}))["workspace_id"]
    ok(other.call("audit_look", {"workspace_id": theirs, "structure_ids": ["s1"], "what": "apart"}))
    (handed_in,) = place.root.glob(f"**/agent/{AGENT_GLB}")
    assert set(orders[3]["held"]) == set(nodes(handed_in))


def test_what_is_not_measured_carries_its_mark_into_the_picture(run, tmp_path, orders):
    from trasluz.modeler.workspace import Modelling

    m = Modelling.create(
        tmp_path / "w", run, {f"s{n}": k for n, k in enumerate(run.shown(), 1)}, made_by="t", opened_by="t"
    )
    ids = {k: i for i, k in m.state.ids.items()}
    candidate = _handed_in(run, tmp_path / "c", {
        ("tube", "ghost"): (moved(run.measured("tube"), (0, 0, 80)), "ghost"),
        ("block", "main"): (moved(run.measured("block"), (30, 0, 0)), "surface"),
    })  # fmt: skip
    made = portrait.portrait(
        m, candidate, {ids["block"]: ("block", "main")}, look="lantern", side="front", close=True
    )
    (job,) = orders
    drawn = nodes(job["model"])
    assert drawn["block"]["decision"] == "measured"  # what the checks reject is not drawn
    assert made.facts["not_accepted_so_measured_is_drawn"] == [ids["block"]]
    if "more" in job:
        assert all(x["tier"] == "D" for x in nodes(job["more"]).values())
        assert made.facts["marks"]["crossed_lines"] == [f"{ids['tube']} ghost"]


def _handed_in(run, folder, parts):
    from trasluz.modeler.records import CandidateManifest, CandidatePart, write_mesh

    (folder / "meshes").mkdir(parents=True)
    said = []
    for (key, part), (mesh, role) in parts.items():
        file = f"meshes/{key}.{part}.npz"
        said.append(CandidatePart(key=key, part=part, role=role, file=file, sha256=write_mesh(mesh, folder / file)))
    CandidateManifest(model_sha256=run.model_sha256, parts=said).save(folder)
    return folder


def test_the_original_images_go_on_the_cut_only_with_consent(place, orders):  # noqa: F811
    r, space, _ = modeller(place, "cut")
    out = ok(look(r, space, "cutaway", side="left_side"))
    assert out["picture"]["code"] == "with_scan" and Path(orders[0]["image"]).is_file()
    assert reason(look(r, space, "cutaway", side="foot")) == "cut_side"
    kept = (place.root / "workspace.json").read_text()
    try:
        for agreed in (False, True):
            ws = as_personal(place, agreed)
            r, space, _ = modeller(ws, f"cut-{int(agreed)}", data_classes=("personal",))
            orders.clear()
            for what in ("lantern", "crystal", "clay", "apart"):
                assert ok(look(r, space, what))["picture"]["code"] == "drawing_only"
            assert not any("image" in job for job in orders)
            asked = look(r, space, "cutaway")
            assert asked["ok"] is agreed and (len(orders) == 5) is agreed
            if not agreed:
                assert reason(asked) == "cut_needs_scan"
    finally:
        (place.root / "workspace.json").write_text(kept)


def test_nothing_is_rendered_for_an_agent_that_gets_no_picture(place, orders):  # noqa: F811
    r, space, _ = modeller(place, "blind-3d", sees=False)
    assert reason(look(r, space, "clay")) == "picture_only"
    r, space, _ = modeller(place, "poor-3d", max_pictures=1)
    ok(look(r, space, "clay"))
    assert reason(look(r, space, "clay")) == "picture_budget"
    assert len(orders) == 1


def test_a_renderer_that_fails_or_is_late_is_a_reason_and_costs_no_picture(place, monkeypatch):  # noqa: F811
    r, space, _ = modeller(place, "late")
    monkeypatch.setattr(studio_run, "find_blender", lambda: None)
    assert reason(look(r, space, "clay")) == "no_blender"
    monkeypatch.setattr(studio_run, "find_blender", lambda: "blender")

    def broken(error):
        def render(path, timeout_s):
            raise error
        return render

    for error, why in (
        (subprocess.TimeoutExpired("blender", 600), "renderer_busy"),
        (studio_run.RenderFailed("exit code 1"), "renderer_failed"),
    ):
        monkeypatch.setattr(studio_run, "render", broken(error))
        assert reason(look(r, space, "clay")) == why
    assert not r.session.pictures and r.session.spent("pictures") == 0


def test_a_slanting_side_is_for_the_looks_in_3d(place):  # noqa: F811
    r, space, _ = modeller(place, "slant")
    assert reason(look(r, space, "surface", side="back_left")) == "slanting_side"


def test_a_look_waits_for_the_card_by_itself_and_the_older_templates_do_not(tmp_path, monkeypatch):
    monkeypatch.setenv("TRASLUZ_GPU_RUN", "/usr/bin/queue")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "not for Blender")
    job = tmp_path / "job.json"
    for template, first, handed_on in (("still", "/usr/bin/queue", False), ("look", "blender", True),
                                       ("compare", "blender", True)):  # fmt: skip
        job.write_text(json.dumps({"template": template}))
        assert studio_run.command("blender", job)[0] == first
        env = studio_run.environment(job)
        assert ("TRASLUZ_GPU_RUN" in env) is handed_on and "DEEPSEEK_API_KEY" not in env
    job.write_text(json.dumps({"template": "../../evil"}))
    with pytest.raises(ValueError, match="no reviewed template"):
        studio_run.command("blender", job)
