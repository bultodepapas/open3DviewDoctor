"""The portable briefs must coexist with existing recipe snapshots."""

from trasluz.app.recipes import BUILTINS, GUIDES, HISTORICAL, describe
from trasluz.app.spine_trials import HYBRIDS, TRIALS
from trasluz.core.recipe import STANDARD, Recipe


def test_experimental_guides_keep_legacy_choices_and_round_trip():
    assert len(TRIALS) == 5
    assert len(HYBRIDS) == 3
    assert GUIDES[-8:] == TRIALS + HYBRIDS
    assert BUILTINS[1:3] == HISTORICAL
    assert len({r.id for r in BUILTINS}) == len(BUILTINS)
    assert len({r.instructions[0].en for r in TRIALS + HYBRIDS}) == 8
    for plan in TRIALS + HYBRIDS:
        item = describe(plan, full=True)
        assert item["group"] == "guide"
        assert plan.reconstruction == STANDARD
        assert Recipe.model_validate(item["recipe"]).id == item["id"]
        assert all(s.en != s.es for s in plan.instructions)


def test_guide_snapshots_remain_separate_on_repeat(start):
    page = start(worker=False)
    catalog = page.ok("GET", "recipes")["recipes"]
    ids = {item["id"] for item in catalog if item["group"] == "guide"}
    assert {r.id for r in TRIALS + HYBRIDS} <= ids
    for recipe in TRIALS + HYBRIDS:
        assert page.ask("DELETE", "recipes/" + recipe.id)[0] == 404
    page.app.start_worker()
    old = HISTORICAL[0]
    study = page.ok("POST", "studies/example", {"recipe_id": old.id})["id"]
    assert page.wait(study, "complete", "failed")["state"] == "complete"
    from test_app_runs import again

    for recipe in TRIALS + HYBRIDS:
        run = again(page, study, recipe_id=recipe.id)
        assert run["state"] == "complete"
        assert run["recipe"]["id"] == recipe.id
    for n, recipe in enumerate((old, *TRIALS, *HYBRIDS), 1):
        making = page.ok("GET", f"studies/{study}/runs/{n}/making")
        assert making["recipe"] == describe(recipe, full=True)
