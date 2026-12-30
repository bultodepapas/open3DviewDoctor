"""Check public math, frozen selection, operator bounds and offline packaging."""

import io
import json
import shutil

import numpy as np
import pytest
import synthesis
import synthesis_fit
import synthesis_local as local
import synthesis_model as model
import synthesis_select as selection
import synthesis_trial as trial
import synthesis_view as view
import ten_blend
import ten_core
import ten_followup
import ten_scenes
import ten_trial
import ten_view


def divergence(p, x, d):
    change = p.retained @ d.reshape(len(d), -1)
    result = np.sum(change.astype(float) ** 2) / 2

    def huber(z):
        return np.where(abs(z) <= 0.105, 0.5 * z**2, 0.105 * (abs(z) - 0.0525))

    for b, y, c in p.blocks:
        r = (b @ x.ravel()).astype(float) - y
        v = b @ d.ravel()
        result += c * np.sum(huber(r + v) - huber(r) - v * np.clip(r, -0.105, 0.105))
    return result


@pytest.mark.parametrize("case", ("twist", "parallel", "rician", "noise_only", "blank"))
def test_box_budget_and_observed_correction(case):
    ref, other, _, _ = ten_scenes.scene(13001, case)
    p = ten_core.prepare(ref, other)
    c = ten_blend.candidates(p)
    for v in c.values():
        v.setflags(write=False)
    spec = model.load()
    x = c["adaptive"]
    cap = synthesis.limit(p, x)
    delta = synthesis.correction(p, c, spec["weights"])
    projected = model.estimate(p, c, spec)
    d = projected - x
    assert np.all(abs(d) <= cap + 1e-7)
    assert np.isfinite(d).all()
    assert np.sqrt(np.mean((p.retained @ d.reshape(len(d), -1)) ** 2)) <= 0.4 * p.sigma + 1e-7
    start = np.clip(
        delta * spec["strength"], np.maximum(-cap, -0.08 - x), np.minimum(cap, 1.08 - x)
    )
    assert divergence(p, x, d) <= divergence(p, x, start) + 1e-7
    if case in ten_scenes.CONTROLS:
        assert not len(ten_trial.surface(projected, p.spacing))
    else:
        assert np.any(abs(d) > 1.0e-4)


def test_public_axes_and_masking():
    ref, others, truth, _ = ten_scenes.scene(13002, "twist")
    hidden = (1, 4, 7)
    result = model.reconstruct(ref, others, hidden=hidden)
    blank = ten_trial.erase(ref, list(hidden))
    other = model.reconstruct(blank, others, hidden=hidden)
    assert result.fused.shape == truth.shape
    np.testing.assert_array_equal(result.affine, truth.affine)
    np.testing.assert_array_equal(result.fused, other.fused)
    np.testing.assert_array_equal(result.prediction, other.prediction)
    p = ten_core.prepare(ref, others, hidden=hidden)
    np.testing.assert_allclose(
        np.moveaxis(p.project(np.moveaxis(result.fused, 2, 0)), 0, 2), result.prediction
    )
    with pytest.raises(ValueError):
        model.reconstruct(ref, others, hidden=(0,))


def test_differential_invariant_to_permuting_axes():
    rng = np.random.default_rng(42)
    x = rng.normal(size=(6, 7, 9))
    pitch = np.array([1.4, 0.8, 1.1])
    for a, b in zip(
        synthesis.differential(x, 0.56, pitch, 0.04),
        synthesis.differential(x.T, 0.56, pitch[::-1], 0.04),
        strict=True,
    ):
        np.testing.assert_allclose(a, b.T, atol=1e-12)


def test_recipe_is_selected_on_development_only(tmp_path):
    test = {s for seeds, _ in trial.SUITES.values() for s in seeds}
    assert len(test) == 24
    assert test.isdisjoint(synthesis_fit.DEV + synthesis_fit.FIT)
    assert set(synthesis_fit.DEV).isdisjoint(synthesis_fit.FIT)
    spec = model.load()
    assert spec["geometry"]["update"] is False and not spec["clinical_validation"]
    for k in ("development.json", "recipe.json"):
        shutil.copyfile(model.FOLDER / k, tmp_path / k)
    assert model.load(tmp_path) == spec
    spec["weights"][0] += 1
    (tmp_path / "recipe.json").write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="recipe"):
        model.load(tmp_path)
    with pytest.raises(ValueError):
        selection.select(
            np.ones((len(synthesis_fit.DEV), len(ten_blend.CASES), len(selection.KEYS), 5))
        )


def test_local_previous_scores_are_reproducible():
    ref, others, _, _ = ten_scenes.scene(13001, "shell")
    scores = local.withheld(ref.image, ref.thickness, others, model.load())
    earlier = ten_followup.audit(ref.image, ref.thickness, others)
    assert set(scores) == set(local.METHODS)
    assert all(scores[k] == earlier[k] for k in ("mixture", "tensor", "fusion", "adaptive"))
    assert np.isfinite(list(scores.values())).all()
    meta = ten_view.header((5, 5, 7), (1, 1, 1), {"local": "Local study"}, scores)
    page = io.StringIO()
    end = view.start(page, meta, surface="approved run")
    assert 'href="../approved%20run/review.html"' in page.getvalue()
    assert 'href="scene.blend"' in page.getvalue()
    assert 'id="validation"' not in page.getvalue()
    assert '"synthesis"' in end
    with pytest.raises(ValueError):
        view.start(io.StringIO(), meta, surface="../elsewhere")


def test_synthetic_receipt_and_report(tmp_path):
    d = trial.verify()
    assert d["controls_per_method"] == 24
    assert set(d["suites"]) == {"challenge", "replay"}
    report = (model.FOLDER / "comparison.html").read_text()
    assert view.evidence(d) in report
    assert 'id="vol-local-' not in report
    assert all(f'id="vol-{c}-synthesis"' in report for c in trial.SUITES["challenge"][1])
    for path in model.FOLDER.iterdir():
        if path.suffix in (".json", ".csv"):
            shutil.copyfile(path, tmp_path / path.name)
    with (tmp_path / "scores.csv").open("a") as stream:
        stream.write("extra,1,none,synthesis,0,0,0,0,0,0,0\n")
    with pytest.raises(ValueError):
        trial.verify(tmp_path)
