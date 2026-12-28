"""Synthetic controls, signed probes and evaluation masks."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from controls import ALIASES, DECK, PRIOR, SOURCES, N, combine, flat, median
from feedback import training
from hybrid import brief
from score16 import NEW, balanced, held_out, restrict
from session import VISIBLE


def samples():
    def band(n, i):
        return [
            40 + i,
            107 + i,
            [15 + 60 * n + i] * 5,
            [40 + 60 * n + i] * 5,
            i / 10,
            3 + i / 10,
            2.1,
            i,
            -i,
            1,
            0.05 * i,
            2,
        ]

    return {
        c: {"bands": [band(n, i) for n in range(N)], "waists": [[i, 1] for _ in range(N - 1)]}
        for i, c in enumerate(SOURCES)
    }


def test_checkpoint_does_not_get_an_extra_vote():
    lib = samples()
    z = median(lib)
    assert np.array_equal(flat(z["bands"][2]), flat(lib["C"]["bands"][2]))
    lib["X"]["bands"][2][0] = 0
    assert median(lib) == z


def test_face_strategy_and_depth_strategy_are_separable():
    lib = samples()
    d = combine(
        "G", {"profiles": "B" * N, "depths": "X" * N, "walls": "A" * (N - 1), "review": "test"}, lib
    )
    for b in d["bands"]:
        assert b[0] == 41 and b[4] == 0.5 and b[10] == 0.05 and b[11] == 2
    assert d["waists"] == lib["A"]["waists"]
    with pytest.raises(ValueError):
        combine(
            "G", {"profiles": "A", "depths": "X" * N, "walls": "A" * (N - 1), "review": ""}, lib
        )


def test_shrinkage_and_per_level_blinding():
    lib = samples()
    assert all(set(d.values()) == set(SOURCES) for d in DECK)
    assert len({d["I"] for d in DECK}) > 1
    for k in ALIASES:
        c = {"votes": k * N, "weights": [0.25] * N, "review": "test"}
        result = combine("H", c, lib)
        for i, row in enumerate(result["bands"]):
            target = flat(lib[DECK[i][k]]["bands"][i])
            np.testing.assert_allclose(
                flat(row), 0.25 * target + 0.75 * flat(median(lib)["bands"][i])
            )
    c.update(votes="Z" * N)
    with pytest.raises(ValueError):
        combine("H", c, lib)
    assert "image-only drawing" not in brief("H")


def test_no_training_picture_can_be_scored():
    n = 13
    cards = {(name, i): None for name in ("source", "ax3", "ax4", "ax5") for i in range(1, n + 1)}
    assert len(list(training(cards))) == len(VISIBLE) + 4
    assert all(not held_out(k, i, n) for k, i in training(cards))
    for k, s in (("t1", 0), ("stir", 0), ("cross", -2), ("cross", 2)):
        assert not held_out(k, 1 + n // 2 + s, n)
    assert not held_out("unknown", 3, n)
    assert held_out("t1", n, n) and held_out("fit3", 2, n)


def test_equal_series_weighting_and_common_depth_support():
    pairs = {c: {f"disc_{i + 1}/example/2": float(i) for i in range(N)} for c in PRIOR}
    support = set(pairs["A"])
    pairs["A"]["disc_2/example/1"] = 1000
    compared = restrict(pairs, support)
    assert compared["means"]["A"] == (N - 1) / 2
    scores = balanced({k: compared for k in NEW}, PRIOR)
    assert scores["means"]["C"] == (N - 1) / 2
    assert scores["omit_one"]["disc_1"]["C"] == N / 2
    with pytest.raises(ValueError):
        restrict(pairs, set())


def test_only_paired_sections_are_marked_as_contributors():
    from pack16 import cohort

    common = {("t1", 3), ("fit5", 2)}
    shown = {("source", 6), ("ax5", 3)}
    assert cohort("source", 6, 11, shown, common) == "Vista del agente"
    assert cohort("ax5", 3, 5, shown, common) == "Vista del agente"
    assert cohort("t1", 6, 11, shown, common) == "Contexto"
    assert cohort("fit5", 2, 5, shown, common) == "Prueba anterior"
    assert cohort("t1", 3, 11, shown, common) == "Prueba nueva"
    assert cohort("t1", 2, 11, shown, common) == "Fuera de la media"


def test_anonymous_candidates_do_not_carry_reviews_or_cohort_scores():
    from feedback import shape_index
    from hybrid import toolset

    lib = samples()
    lib["B"]["review"] = "off limits"
    assert all(set(v) == {"bands", "waists"} for v in shape_index(lib).values())
    assert {t["name"] for t in toolset("F")} == {"profile", "project"}
    for k in "GH":
        assert {t["name"] for t in toolset(k)} == {"survey", "project"}
    assert "off limits" not in brief("H")


def test_candidate_blending_preserves_sources_and_rejects_invalid_weights():
    import copy

    lib = samples()
    frozen = copy.deepcopy(lib)
    vote = {"votes": "I" * N, "weights": [0.25] * N, "review": "trial"}
    combine("H", vote, lib)
    assert lib == frozen
    for weight in (None, True, 0.4, -1, float("nan")):
        with pytest.raises(ValueError):
            combine("H", dict(vote, weights=[weight] * N), lib)


def test_invalid_intermediate_export_fails_even_when_final_is_unchanged(tmp_path):
    import json

    from export16 import documents

    got = {"profiles": "A" * N, "depths": "D" * N, "walls": "E" * (N - 1), "review": "trial"}
    for tag in ("1", "2", "final"):
        (tmp_path / f"step-{tag}.json").write_text(json.dumps(got))
    lib = samples()
    (tmp_path / "design.json").write_text(json.dumps(combine("G", got, lib)))
    assert len(documents(tmp_path, "G", lib)) == 3
    (tmp_path / "step-2.json").write_text(json.dumps(dict(got, profiles="B" * N)))
    with pytest.raises(ValueError, match="profiles"):
        documents(tmp_path, "G", lib)


def test_display_axes_and_origin_must_agree_with_the_native_judge():
    from score16 import check_frame

    from trasluz.simulate.section import Plane

    mat = np.array([[0.0, -1, 0, 17], [1, 0, 0, 4], [0, 0, 1, 3], [0, 0, 0, 1]])
    card = {"size": [71, 42], "matrix": np.linalg.inv(mat)}
    native = Plane(np.zeros((71, 42)), np.eye(4), 1.0)
    check_frame(mat, card, native)
    with pytest.raises(ValueError, match="planes"):
        check_frame(mat, dict(card, size=[42, 71]), native)
    card["matrix"][0, 3] += 1
    with pytest.raises(ValueError, match="planes"):
        check_frame(mat, card, native)
