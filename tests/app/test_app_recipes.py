"""A modelling plan travels from the catalogue through the queue to a real phantom run."""

import json

from app_helpers import stop
from test_app_runs import again, wide, window  # noqa: F401


def custom(page):
    item = page.ok("GET", "recipes")["recipes"][0]
    assert item["group"] == "recommended"
    recipe = item["recipe"]
    recipe["name"] = {"en": "Test plan", "es": "Plan de prueba"}
    recipe["instructions"] = [{"en": "Private direction", "es": "Instrucción privada"}]
    recipe["reconstruction"].update(passes=["surface"], iterations=25)
    return recipe


def test_recipe_is_bound_before_processing_and_kept_after_removal(start):
    page = start(worker=False)
    recipe = custom(page)
    kept = page.ok("POST", "recipes", recipe)
    assert kept["group"] == "custom"
    assert kept == page.ok("POST", "recipes", recipe)
    chosen = {"recipe_id": kept["id"]}
    study = page.ok("POST", "studies/example", chosen)["id"]
    stop(page.app)
    page = start(worker=False)
    assert kept in page.ok("GET", "recipes")["recipes"]
    page.ok("DELETE", "recipes/" + kept["id"])
    assert page.ask("POST", "studies/example", chosen)[0] == 422
    page.app.start_worker()
    assert page.wait(study, "complete", "failed")["state"] == "complete"
    path = f"studies/{study}/runs/1/making"
    original = page.ok("GET", path)
    assert original["recipe"] == kept
    made = original["making"]["record"]
    stages = {s["name"]: s["settings"] for s in made["stages"]}
    assert stages["ingest"]["planned_passes"] == ["surface"]
    assert stages["mesh"]["iterations"] == 25
    assert "Private direction" not in json.dumps(made)
    assert "Private direction" not in (page.app.data / "audit.jsonl").read_text()
    assert again(page, study)["recipe"]["group"] == "recommended"
    assert again(page, study, **chosen)["recipe"]["id"] == kept["id"]
    assert page.ok("GET", path) == original


def test_only_known_recipes_and_bounded_passes_are_accepted(start):
    page = start(worker=False)
    recipe = custom(page)
    for passes in ([], ["fusion", "surface"], ["shell"], ["surface", "refine"], ["surface"] * 2):
        bad = {**recipe["reconstruction"], "passes": passes}
        assert page.ask("POST", "recipes", {**recipe, "reconstruction": bad})[0] == 422
    for bad in (
        {"iterations": True},
        {"iterations": 151},
        {"check": False},
        {"outline_iterations": 0},
    ):
        assert (
            page.ask(
                "POST", "recipes", {**recipe, "reconstruction": {**recipe["reconstruction"], **bad}}
            )[0]
            == 422
        )
    for bad in ({"script": "x"}, {"format": "v2"}, {"instructions": ["x"]}, {"version": 1}):
        assert page.ask("POST", "recipes", {**recipe, **bad})[0] == 422
    for bad in (
        {"views": []},
        {"views": ["left", "left"]},
        {"material": "python"},
        {"frame_percent": 1},
        {"slices": 4},
        {"looks": ["execute"]},
    ):
        assert page.ask("POST", "recipes", {**recipe, "blender": bad})[0] == 422
    page.ok("POST", "recipes", recipe)
    assert page.ask("POST", "recipes", {**recipe, "instructions": []})[0] == 409
    body = {"kind": "personal", "allowed": True, "recipe_id": "missing"}
    assert page.ask("POST", "studies", body)[0] == 422
    assert page.ok("GET", "studies")["studies"] == []
    historical = page.ok("GET", "recipes")["recipes"][1]
    assert page.ask("DELETE", "recipes/" + historical["id"])[0] == 404
    created = page.ok("POST", "studies", {**body, "recipe_id": historical["id"]})
    assert created["recipe"]["group"] == "historical"


def test_custom_recipe_in_both_languages_and_another_run(start, window):  # noqa: F811
    page = start()
    page.ok("PUT", "mode", {"mode": "patient"})
    w = window(page, width=390)
    recipe = custom(page)
    w.locator(".recipe-picker input[type=file]").set_input_files(
        {
            "name": "recipe.json",
            "mimeType": "application/json",
            "buffer": json.dumps(recipe).encode(),
        }
    )
    w.get_by_text("Recipe saved and selected.").wait_for()
    key = w.get_by_label("Modelling recipe").input_value()
    w.locator("label[lang=es]").click()
    assert w.get_by_label("Receta de modelado").input_value() == key
    w.get_by_text("Pasadas e instrucciones", exact=True).click()
    w.get_by_text("Instrucción privada").wait_for()
    assert not wide(w)
    w.get_by_role("button", name="Añadir un objeto de prueba").click()
    w.get_by_role("tab", name="Detalles y archivos").click(timeout=60000)
    w.get_by_role("button", name="Procesar de nuevo").click()
    menu = w.locator("dialog select")
    assert menu.input_value() == key
    historical = page.ok("GET", "recipes")["recipes"][1]
    menu.select_option(historical["id"])
    assert not wide(w)
    w.get_by_role("button", name="Sí, ejecutarlo").click()
    w.wait_for_url("**/2")
    study = page.ok("GET", "studies")["studies"][0]
    assert [r["recipe"]["id"] for r in study["runs"]] == [historical["id"], key]
    assert not w.trouble


def test_settings_can_make_and_download_a_variation(start, window):  # noqa: F811
    page = start(worker=False)
    page.ok("PUT", "mode", {"mode": "professional"})
    w = window(page, "#/settings", width=375)
    box = w.locator(".recipe-card")
    box.get_by_role("button", name="Create a variation").click()
    box.get_by_label("New name").fill("My recipe")
    box.locator("textarea").fill("Inspect a copy.\nReview each change.")
    tick = box.locator("input[type=checkbox]").first
    assert tick.bounding_box()["width"] < 40
    tick.uncheck()
    assert not wide(w)
    box.get_by_role("button", name="Save", exact=True).click()
    box.get_by_text("Recipe saved and selected.").wait_for()
    with w.expect_download() as file:
        box.get_by_text("Download JSON").click()
    saved = json.loads(file.value.path().read_text())
    assert saved["name"]["es"] == "My recipe"
    assert saved["reconstruction"]["passes"] == ["surface"]
    assert len(saved["instructions"]) == 2
    assert not w.trouble


def test_directions_require_modelling_and_are_only_a_draft(start, window):  # noqa: F811
    page = start()
    page.ok("PUT", "mode", {"mode": "patient"})
    guide = next(r for r in page.ok("GET", "recipes")["recipes"] if r["group"] == "guide")
    study = page.ok("POST", "studies/example", {"recipe_id": guide["id"]})["id"]
    assert page.wait(study, "complete", "failed")["state"] == "complete"
    page.ok("PUT", "settings", {"kind": "standin", "model": "standin"})
    recipient = page.ok("GET", "settings")["provider"]["recipient"]
    page.ok("POST", f"studies/{study}/chat/consent", {"recipient": recipient})
    w = window(page, f"#/study/{study}")
    w.locator("#ask").click()
    w.locator("#question").wait_for()
    assert not w.locator(".recipe-draft").count()
    page.ok("POST", f"studies/{study}/modelling", {"on": True})
    w.reload()
    w.locator("#ask").click()
    w.locator(".recipe-draft button").click()
    assert guide["recipe"]["instructions"][0]["en"] in w.locator("#question").input_value()
    assert not page.ok("GET", f"studies/{study}/chat")["open"]
    assert not w.trouble
