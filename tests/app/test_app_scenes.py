"""Scene exports on synthetic inputs. The two Blender integrations run with a local bpy Python."""

import os
import sys
from pathlib import Path

import pytest
from app_helpers import fake_blender, phantom_files, until
from pydicom.uid import ComputedRadiographyImageStorage
from test_app_runs import example, window  # noqa: F401

from trasluz.app import scenes

sys.path.append(str(Path(__file__).parents[1] / "ingest"))
import synthetic_dicom as sd


def radiograph(page, folder):
    tags = sd.Tags(modality="CR", sop_class=ComputedRadiographyImageStorage)
    (file,) = sd.write_classic(sd.regular(n=1), folder, tags)
    study = page.ok("POST", "studies", {"kind": "synthetic", "allowed": True})["id"]
    page.ok("PUT", f"studies/{study}/files/0", file.read_bytes())
    page.ok("POST", f"studies/{study}/finish", {"files": 1})
    found = page.wait(study, "complete", "failed", "refused", "stopped")
    assert found["about"]["kinds"] == ["XR"]
    assert found["state"] in ("refused", "failed")
    return study


def test_render_orders_come_from_the_chosen_plan(start, tmp_path, monkeypatch):
    monkeypatch.setenv("TRASLUZ_BLENDER", str(fake_blender(tmp_path)))
    page = start()
    item = next(
        r
        for r in page.ok("GET", "recipes")["recipes"]
        if r["name"]["en"].startswith("Spine Lab V12")
    )
    study = page.ok("POST", "studies/example", {"recipe_id": item["id"]})["id"]
    until(
        lambda: (page.study(study)["pictures"] or {}).get("state") in ("made", "failed", "partly"),
        90,
    )
    orders = page.ok("GET", f"studies/{study}/pictures")["orders"]
    assert {o["look"] for o in orders} == {"layers", "cutaway"}
    for order in orders:
        assert {p["view"] for p in order["pictures"]} == set(item["recipe"]["blender"]["views"])


def test_scene_needs_a_runtime_and_an_explicit_choice_for_pixels(start, monkeypatch, tmp_path):
    monkeypatch.delenv("TRASLUZ_BPY_PYTHON", raising=False)
    page = start()
    study = example(page)
    assert page.ask("POST", f"studies/{study}/scene", {}) == (422, {"error": "scene_unavailable"})
    xr = radiograph(page, tmp_path / "radiograph")
    monkeypatch.setattr(scenes, "command", lambda: ["unused"])
    assert page.ask("POST", f"studies/{xr}/scene", {}) == (422, {"error": "scene_image"})
    assert not list(page.app.data.glob(".scene-*"))


@pytest.mark.skipif(not os.getenv("TRASLUZ_BPY_PYTHON"), reason="requires Blender 5.2 Python")
def test_blender_reopens_verified_3d_and_xray_scenes(start, window, tmp_path):  # noqa: F811
    page = start()
    page.ok("PUT", "mode", {"mode": "patient"})
    study = example(page)
    w = window(page, f"#/study/{study}", width=390)
    w.get_by_role("button", name="Blender", exact=True).click()
    w.get_by_label("Modelling recipe").select_option(label="Spine Lab V13 · discs · v1")
    w.locator("dialog").get_by_text("By part · Glass", exact=False).wait_for()
    tick = w.get_by_label("Pack image slices")
    assert tick.bounding_box()["width"] < 40
    tick.check()
    with w.expect_download(timeout=60000) as event:
        w.get_by_role("button", name="Download .blend").click()
    assert event.value.suggested_filename == "scene.blend"
    assert event.value.path().stat().st_size > 10000
    assert page.study(study)["recipe"]["group"] == "recommended"
    assert not w.trouble
    xr = radiograph(page, tmp_path / "radiograph")
    code, headers, blob = page.raw("POST", f"/api/studies/{xr}/scene", {"include_images": True})
    assert code == 200 and "scene.blend" in headers["Content-Disposition"]
    assert len(blob) > 10000 and sd.SECRET.encode() not in blob
    ct = page.upload(phantom_files(tmp_path / "ct")[0].read_bytes(), scan="CT")
    assert page.wait(ct, "failed")["error"]["kind"] == "segmentation_unavailable"
    assert page.ask("POST", f"studies/{ct}/scene", {})[0] == 422
    code, _, blob = page.raw("POST", f"/api/studies/{ct}/scene", {"include_images": True})
    assert code == 200 and len(blob) > 10000
    until(lambda: not list(page.app.data.glob(".scene-*")))
