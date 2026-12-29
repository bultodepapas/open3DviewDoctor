"""The portable briefs must coexist with existing recipe snapshots."""

from trasluz.app.recipes import BUILTINS, GUIDES, HISTORICAL, describe
from trasluz.app.spine_trials import HYBRIDS, TRIALS, V17, V18, V19, V20, V21, V22
from trasluz.core.recipe import STANDARD, Recipe

EXPERIMENTS = TRIALS + HYBRIDS + V17 + (V18, V19) + V20 + V21 + V22


def test_experimental_guides_keep_legacy_choices_and_round_trip():
    assert len(TRIALS) == 5
    assert len(HYBRIDS) == 3
    assert len(V17) == 3
    assert GUIDES[-len(EXPERIMENTS) :] == EXPERIMENTS
    assert V18.name.en.startswith("Spine Lab V18L · ")
    assert V18.name.es.startswith("Spine Lab V18L · ")
    assert V19.name.en.startswith("Spine Lab V19O · ")
    assert V19.name.es.startswith("Spine Lab V19O · ")
    for letter, recipe in zip("TUV", V21, strict=True):
        assert recipe.name.en.startswith(f"Spine Lab V21{letter} · ")
        assert recipe.name.es.startswith(f"Spine Lab V21{letter} · ")
        assert recipe.name.en != recipe.name.es
        assert all(s.en == s.es for s in recipe.instructions)
        assert all(
            word in " ".join(s.en.lower() for s in recipe.instructions)
            for word in ("disc", "nerve", "tendon", "cartilage")
        )
    for letter, recipe in zip("WXY", V22, strict=True):
        assert recipe.name.en.startswith(f"Spine Lab V22{letter} · ")
        assert recipe.name.es.startswith(f"Spine Lab V22{letter} · ")
        assert recipe.name.en != recipe.name.es
        assert all(s.en == s.es for s in recipe.instructions)
        text = " ".join(s.en.lower() for s in recipe.instructions)
        for word in ("disc", "cartilage", "crossing", "lock", "one supported disc at a time"):
            assert word in text
    for letter, recipe in zip("PQRS", V20, strict=True):
        assert recipe.name.en.startswith(f"Spine Lab V20{letter} · ")
        assert recipe.name.es.startswith(f"Spine Lab V20{letter} · ")
    for letter, recipe in zip("IJK", V17, strict=True):
        assert recipe.name.en.startswith(f"Spine Lab V17{letter} · ")
        assert recipe.name.es.startswith(f"Spine Lab V17{letter} · ")
    assert BUILTINS[1:3] == HISTORICAL
    assert len({r.id for r in BUILTINS}) == len(BUILTINS)
    assert len({r.instructions[0].en for r in EXPERIMENTS}) == len(EXPERIMENTS)
    for plan in EXPERIMENTS:
        item = describe(plan, full=True)
        assert item["group"] == "guide"
        assert plan.reconstruction == STANDARD
        assert Recipe.model_validate(item["recipe"]).id == item["id"]
        if plan not in V21 + V22:
            assert all(s.en != s.es for s in plan.instructions)


def test_guide_snapshots_remain_separate_on_repeat(start):
    page = start(worker=False)
    catalog = page.ok("GET", "recipes")["recipes"]
    ids = {item["id"] for item in catalog if item["group"] == "guide"}
    assert {r.id for r in EXPERIMENTS} <= ids
    for recipe in EXPERIMENTS:
        assert page.ask("DELETE", "recipes/" + recipe.id)[0] == 404
    page.app.start_worker()
    old = HISTORICAL[0]
    study = page.ok("POST", "studies/example", {"recipe_id": old.id})["id"]
    assert page.wait(study, "complete", "failed")["state"] == "complete"
    from test_app_runs import again

    for recipe in EXPERIMENTS:
        run = again(page, study, recipe_id=recipe.id)
        assert run["state"] == "complete"
        assert run["recipe"]["id"] == recipe.id
    for n, recipe in enumerate((old, *EXPERIMENTS), 1):
        making = page.ok("GET", f"studies/{study}/runs/{n}/making")
        assert making["recipe"] == describe(recipe, full=True)
