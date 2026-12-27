"""Two entries of a history in one picture. A small program stands in for Blender; what the real one
draws and measures is tested in tests/studio."""

import json
import re

import pytest
from app_helpers import fake_blender, until
from test_app_modelling import GET, audited, decisions, handed_in
from test_app_runs import again, example, ready, window  # noqa: F401


@pytest.fixture
def drawing(start, tmp_path, monkeypatch):
    monkeypatch.setenv("TRASLUZ_BLENDER", str(fake_blender(tmp_path)))


def ask(page, study, a, b, **more):
    return page.ask("POST", f"studies/{study}/pairs", {"a": a, "b": b, "language": "en"} | more)


def pairs(page, study):
    return page.ok("GET", f"studies/{study}/pairs")["pairs"]


def made(page, study, number):
    return until(
        lambda: next(
            (p for p in pairs(page, study) if p["number"] == number and p["state"] == "made"), None
        )
    )


def test_two_runs_in_one_picture(drawing, start):
    page = start()
    study = example(page)
    again(page, study)
    assert page.ok("GET", f"studies/{study}/pairs") == {"pairs": [], "can_draw": True}
    status, one = ask(page, study, "1", "2")
    assert status == 200 and (one["number"], one["a"], one["b"], one["view"]) == (1, "1", "2", "left")
    done = made(page, study, 1)
    code, _, picture = page.raw("GET", f"/api/studies/{study}/pairs/1.png")
    assert (code, picture) == (200, b"\x89PNG left.png")
    saved = page.raw("GET", f"/api/studies/{study}/pairs/1.png?save=1")[1]
    assert "side-by-side-1.png" in saved["Content-Disposition"]

    # What the renderer was given: both files with their hashes, and which run each of them is.
    folder = page.app.store.folder(study) / "pairs"
    job = json.loads((folder / "1/job.json").read_text())
    assert (job["template"], job["run"], job["other_run"]) == ("compare", 1, 2)
    assert job["model"] != job["other_model"]
    assert re.fullmatch("[0-9a-f]{64}", job["other_model_sha256"])

    # Asked for again it is the same picture; from another side, or the other way round, it is not.
    assert ask(page, study, "1", "2") == (200, done)
    assert ask(page, study, "2", "1")[1]["number"] == 2
    assert ask(page, study, "1", "2", view="posterior_left")[1]["number"] == 3
    made(page, study, 3)
    assert page.raw("GET", f"/api/studies/{study}/pairs/3.png")[2] == b"\x89PNG posterior_left.png"

    # A picture whose record does not fit the order, or says that a surface moved, is not shown.
    path = folder / "3/renders/render.json"
    record = json.loads(path.read_text())
    path.write_text(json.dumps(record | {"other_geometry": {"unchanged": False}}))
    assert [p["state"] for p in pairs(page, study) if p["number"] == 3] == ["failed"]
    assert page.raw("GET", f"/api/studies/{study}/pairs/3.png")[0] == 404

    # With a run go its pictures beside others.
    until(lambda: not page.app.worker.busy_with(study))
    page.ok("DELETE", f"studies/{study}/runs/2")
    assert pairs(page, study) == [] and not any(folder.iterdir())
    assert page.raw("GET", f"/api/studies/{study}/pairs/1.png")[0] == 404


def test_what_is_no_pair(drawing, start, monkeypatch, tmp_path):
    page = start()
    study = example(page)
    again(page, study)
    for a, b, status, code in [
        ("1", "1", 409, "same_twice"),
        ("1", "3", 404, "not_found"),
        ("1", "2.1", 404, "not_found"),
        ("1", "../2", 409, "malformed"),
        ("1", "2.1h", 409, "malformed"),
    ]:
        got, said = ask(page, study, a, b)
        assert (got, said["error"]) == (status, code), (a, b)
    assert ask(page, study, "1", "2", view="inside")[0] == 409
    assert ask(page, study, "1", "2", language="xx")[0] == 400
    assert pairs(page, study) == []
    monkeypatch.setenv("TRASLUZ_BLENDER", str(tmp_path / "gone"))
    status, said = ask(page, study, "1", "2")
    assert (status, said["error"]) == (409, "no_blender")


def test_the_measured_model_beside_an_ai_version(ready, tmp_path, monkeypatch):  # noqa: F811
    page, study = ready
    handed_in(page, study, GET, decisions(("s2", "main", "no_objection")), "Done.")
    audited(page, study)
    # Only now: the sandbox for scripts would take the stand-in for the real program.
    monkeypatch.setenv("TRASLUZ_BLENDER", str(fake_blender(tmp_path)))
    status, one = ask(page, study, "1", "1.1")
    assert status == 200, one
    made(page, study, one["number"])
    job = json.loads((page.app.store.folder(study) / "pairs/1/job.json").read_text())
    assert job["other_agent_version"] == 1 and "agent_version" not in job
    assert "agent" in job["other_model"] and "agent" not in job["model"]
    # The version itself can be ordered as a picture too, and its text says what it is.
    look = {"tool": "render_look", "look": "clay", "model": "ai_version"}
    order = page.ok("POST", f"studies/{study}/runs/1/pictures", look)
    assert "version that an AI agent worked on" in order["drawing_text"]["en"]


def test_both_forms_on_the_page(drawing, start, window):  # noqa: F811
    page = start()
    page.ok("PUT", "mode", {"mode": "patient"})
    study = example(page)
    again(page, study)
    until(lambda: page.study(study)["pictures"]["state"] == "made")
    w = window(page, f"#/study/{study}")
    w.get_by_role("tab", name="Pictures").click()
    form = w.locator("#picture-form")
    form.get_by_label("How it is drawn").select_option("lantern")
    lit = form.get_by_label("Structure that is lit")
    name = lit.locator("option").nth(1).inner_text()
    lit.select_option(label=name)
    form.get_by_label("View", exact=True).select_option("posterior_left")
    before = w.locator("#panel .order").count()
    form.get_by_role("button", name="Make the picture").click()
    w.locator("#panel .order img[src$='posterior_left.png']").wait_for()
    assert w.locator("#panel .order").count() == before + 1
    # What was chosen is still chosen, also in the other language.
    assert lit.locator("option:checked").inner_text() == name
    w.locator("label[lang=es]").click()
    assert form.get_by_label("Cómo se dibuja").input_value() == "lantern"
    w.locator("label[lang=en]").click()

    w.goto(f"{page.app.url}#/history/{study}")
    both = w.locator("#pairs")
    both.wait_for()
    assert both.get_by_label("First").input_value() == "1"
    assert both.get_by_label("Second").input_value() == "2"
    both.get_by_role("button", name="Make the picture").click()
    both.locator("#pair-1 img").wait_for()
    both.get_by_text("Run 1 and Run 2 · view: the patient’s left").wait_for()
    assert w.trouble == []
