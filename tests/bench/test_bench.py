"""The bench against a solid whose formula is known: an ellipsoid seen by three thick series."""

import dataclasses
from pathlib import Path

import numpy as np
import pytest
from series_phantom import BODY, CENTRE, coarse, image, labels, moved

from trasluz.bench import Case, Recipe, View, build, survey
from trasluz.bench.session import MEASURED, Bench, Refused

SHIFT = np.array([0.0, 1.2, -0.8])


def off(points) -> np.ndarray:
    """Distance to the ellipsoid, to first order, in mm."""
    p = points - CENTRE
    f = np.sqrt(((p / BODY) ** 2).sum(1))
    return np.abs(f - 1) * f / np.linalg.norm(p / BODY**2, axis=1)


def view(view_id: str, plane: str, seed: int, motion=None) -> View:
    how = {"bumps": (), "motion": motion}
    return View(view_id, image(plane, noise=4, seed=seed, **how), coarse(labels(plane, **how)), "T2")


@pytest.fixture(scope="module")
def case() -> Case:
    # The person moved before the axial series; its affine does not know.
    return Case((view("v1", "sag", 1), view("v2", "cor", 2), view("v3", "ax", 3, moved(SHIFT))), {1: "solid"})


@pytest.fixture(scope="module")
def bench(case) -> Bench:
    made = Bench(case)
    made.build(["solid"], "trace", Recipe())
    made.build(["solid"], "trace-v2", Recipe(views=["v2"]))
    return made


def test_the_survey_reads_the_series_and_the_edge(case):
    got = survey(case)
    assert [v.direction for v in got.views] == ["sagittal", "coronal", "axial"]
    assert [v.home for v in got.views] == [True, False, False]
    assert all(v.pixel_mm == pytest.approx(0.6) and v.interval_mm == pytest.approx(4.5) for v in got.views)
    assert all(v.registered for v in got.views)
    # The solid was defined at home; a point of the axial series lies where the motion says.
    assert np.linalg.norm(case.moved("v3").matrix[:3, 3] + SHIFT) < 0.4
    (solid,) = got.structures
    assert solid.key == "solid" and solid.touches == ()
    home = solid.seen[0]
    assert home.brighter_outside < 0.05  # the phantom is bright inside
    assert home.on_edge > home.by_chance + 0.3
    assert {"another_series_can_judge", "another_series_can_fill"} <= set(solid.hints)


def test_a_traced_outline_is_nearer_to_the_solid(case):
    model = build(case, [1], Recipe(outline="model"))
    traced = build(case, [1], Recipe())
    assert model.used == traced.used == ("v1",)
    assert np.median(off(traced.meshes[1].points)) < np.median(off(model.meshes[1].points))
    assert traced.refine[1].changed and traced.fits_labels[1]


def test_a_series_that_had_no_part_is_the_judge(bench):
    rows = {r["name"]: r for r in (bench.row("solid", v) for v in bench.variants["solid"].values())}
    assert set(rows) == {MEASURED, "trace", "trace-v2"}
    short = {r["name"]: r for r in bench.compare("solid", against="trace")}
    assert short["trace"]["counts_as"] == "the_same" and short[MEASURED]["counts_as"] == "worse"
    assert set(short["trace-v2"]["judges"]) == {"v3"} and "differences" in short["trace-v2"]
    roles = {w["view"]: w["role"] for w in rows["trace-v2"]["witnesses"]}
    assert roles["v1"] == "built_from" and roles["v2"] == "used"
    assert all(w["role"] != "judge" or w["view"] == "v3" for w in rows["trace-v2"]["witnesses"])
    assert rows[MEASURED]["from_measured_mean_mm"] == pytest.approx(0, abs=1e-6)
    judge = next(w for w in rows["trace"]["witnesses"] if w["role"] == "judge")
    assert judge["net"] == pytest.approx(judge["on_edge"] - judge["by_chance"], abs=2e-3)
    assert 0 < judge["spread"] < 0.1
    # Noise apart, the phantom's edge is where its formula says: the traced outline is nearer.
    assert rows["trace"]["counts_as"] == "shown_better" and rows["trace"]["losses"] == []
    assert rows["trace-v2"]["gains"] and rows[MEASURED]["counts_as"] == "measured"


def test_what_left_the_models_outline_is_not_kept(bench):
    good = bench.variants["solid"]["trace"]
    far = dataclasses.replace(good, name="far", scores=dataclasses.replace(good.scores, from_measured_p95_mm=9.0))
    open_ = dataclasses.replace(good, name="open", scores=dataclasses.replace(good.scores, fits_labels=False))
    bench.variants["solid"] |= {"far": far, "open": open_}
    try:
        for name, reason in (("far", "too_far_from_measured"), ("open", "does_not_give_back_its_outlines")):
            with pytest.raises(Refused) as refusal:
                bench.keep("solid", name)
            assert refusal.value.code == "not_kept" and reason in refusal.value.said["reasons"]
        said = bench.keep("solid", "trace")
        # The verdict comes from the slices of the judges that were not shown.
        assert said["kept"] == "trace" and said["on_held_back_slices"]["counts_as"] == "shown_better"
        assert bench.result()["solid"] is good.mesh
        assert bench.keep("solid", MEASURED)["on_held_back_slices"]["counts_as"] == "measured"
    finally:
        del bench.variants["solid"]["far"], bench.variants["solid"]["open"]


def test_orders_that_cannot_be_carried_out(bench):
    with pytest.raises(Refused, match="unknown_structure"):
        bench.build(["liver"], "x", Recipe())
    with pytest.raises(Refused, match="unknown_series"):
        bench.build(["solid"], "x", Recipe(views=["v9"]))
    with pytest.raises(Refused, match="name_taken"):
        bench.build(["solid"], MEASURED, Recipe())
    with pytest.raises(ValueError):
        Recipe(reach_mm=30)


# -- contours as vectors ----------------------------------------------------------------------


def test_every_series_gives_outlines_of_the_solid_in_home_millimetres(case):
    from trasluz.bench.layers import cage, cage_obj

    lines = cage(case, 1, Recipe())
    assert set(lines) == {"v1", "v2", "v3"}
    for view_id, some in lines.items():
        points = np.concatenate(some)
        # Slices are 4 mm thick: an outline is that of the solid averaged across the slice.
        assert np.median(off(points)) < 0.5, view_id
        assert np.percentile(off(points), 95) < 1.6, view_id
    text = cage_obj(lines)
    assert text.count("\no ") == 3 and text.count("\nl ") == sum(len(s) for s in lines.values())
    assert text.count("\nv ") == sum(len(line) for s in lines.values() for line in s)


def test_a_slice_is_a_sheet_in_millimetres_that_knows_its_place(case, bench):
    import xml.etree.ElementTree as ET

    from trasluz.bench.layers import model_lines, section_lines, slice_svg, traced_lines

    home = case.home
    cut = section_lines(case, home, bench.variants["solid"]["trace"].mesh)
    middle = sorted(cut)[len(cut) // 2]
    layers = {
        "model": model_lines(home, 1)[middle],
        "traced": traced_lines(case, home, 1, Recipe())[middle],
        "variant:trace": cut[middle],
    }
    root = ET.fromstring(slice_svg(home, middle, layers))
    space = "{http://www.w3.org/2000/svg}"
    assert [g.get("id") for g in root.iter(space + "g")] == list(layers)
    assert root.find(space + "image") is not None
    assert ET.fromstring(slice_svg(home, middle, layers, scan=False)).find(space + "image") is None
    # A point of the drawing, taken to LPS with the sheet's own matrix, lies on the solid.
    m = np.array(root.get("data-to-lps").split(), float).reshape(3, 3)
    path = next(root.iter(space + "path")).get("d")  # the model's outline: straight pieces
    xy = np.array([p.split() for p in path[1:-2].split(" L")], float)
    assert all(" C" in p.get("d") for g in root.iter(space + "g") if g.get("id") != "model" for p in g)
    lps = np.column_stack([xy, np.ones(len(xy))]) @ m.T
    assert np.median(off(lps)) < 1.0  # the model's own outline: steps of 1.5 mm
    # The section of the variant on the other series is where that series was taken.
    other = section_lines(case, case.view("v3"), bench.variants["solid"]["trace"].mesh)
    assert len(other) >= 5


def test_every_series_decides_near_its_own_slices(case):
    """Two bumps narrower than the slice interval: the sagittal series misses what the others show.
    The home slices stay as they are, and the surface between them comes nearer to the solid."""
    from series_phantom import BUMPS, inside

    views = tuple(
        View(i, image(plane, noise=4, seed=n), coarse(labels(plane)), "T2")
        for n, (i, plane) in enumerate((("v1", "sag"), ("v2", "cor"), ("v3", "ax")), start=1)
    )
    bumpy = Case(views, {1: "solid"})
    alone = build(bumpy, [1], Recipe())
    both = build(bumpy, [1], Recipe(views=["v2", "v3"], between="every_series"))
    assert both.used == ("v1", "v2", "v3") and both.fits_labels[1]

    def wrong(mesh) -> float:
        """Share of the points near a bump that lie more than 1 mm inside or outside the solid."""
        near = np.zeros(len(mesh.points), bool)
        for middle, radius in BUMPS:
            near |= np.linalg.norm(mesh.points - CENTRE - middle, axis=1) < radius + 2
        p, n = mesh.points[near], mesh.points[near] - CENTRE
        n = n / np.linalg.norm(n, axis=1)[:, None]
        return float(np.mean(~inside(p - n) | inside(p + n)))

    assert wrong(both.meshes[1]) < wrong(alone.meshes[1])


def test_what_the_held_back_slices_speak_against_is_not_kept(bench):
    good = bench.variants["solid"]["trace"]
    base = bench.variants["solid"][MEASURED].scores.held
    # A variant whose judges, on the slices that were not shown, see less of it on an edge.
    worse = tuple(dataclasses.replace(w, net=w.net - 0.3) for w in base)
    bad = dataclasses.replace(good, name="tuned", scores=dataclasses.replace(good.scores, held=worse, between_slices_mm=None))
    bench.variants["solid"]["tuned"] = bad
    try:
        said = bench.keep("solid", "tuned")
        assert said["kept"] == MEASURED and said["not_kept"] == "tuned"
        assert said["on_held_back_slices"]["counts_as"] == "worse"
        assert bench.result()["solid"] is bench.variants["solid"][MEASURED].mesh
    finally:
        del bench.variants["solid"]["tuned"]


def test_inspect_says_where_a_variant_and_a_series_disagree(bench, tmp_path):
    bench.folder = tmp_path
    try:
        got = bench.inspect("solid", "trace", "v3")
    finally:
        bench.folder = None
    assert got["role"] == "judge" and got["slices_compared"] >= 5
    # The phantom is the same solid in every series: a traced surface and a traced outline agree.
    assert got["apart_mean_mm"] < 0.6
    # Worst first; a slice that only grazes the solid comes after every slice that cuts it.
    full = [r["apart_mean_mm"] for r in got["worst_slices"] if not r["grazes"]]
    assert full == sorted(full, reverse=True)
    assert [r["grazes"] for r in got["worst_slices"]] == sorted(r["grazes"] for r in got["worst_slices"])
    assert len(got["sheets"]) == 3
    for sheet in got["sheets"]:
        assert Path(sheet).read_bytes().startswith(b"\x89PNG") and Path(sheet).with_suffix(".svg").read_text().startswith("<svg")
    # A traced surface is neither larger nor smaller than the traced outline of the same solid.
    assert abs(got["variant_outside_by_mm"]) < 0.3
    assert not got["worst_slices"][0]["grazes"]
    with pytest.raises(Refused, match="unknown_variant"):
        bench.inspect("solid", "nothing", "v3")


def test_a_curve_takes_away_the_wiggle_of_pixels_and_nothing_larger():
    from trasluz.bench.layers import CURVE_TOLERANCE, curve

    angle = np.linspace(0, 2 * np.pi, 160, endpoint=False)
    ellipse = np.column_stack([40 + 22 * np.sin(angle), 50 + 31 * np.cos(angle)])
    jitter = np.random.default_rng(3).normal(0, 0.08, ellipse.shape)
    pieces, off = curve(ellipse + jitter)
    assert off <= CURVE_TOLERANCE and pieces.shape[1:] == (4, 2)
    assert np.allclose(pieces[:-1, 3], pieces[1:, 0]) and np.allclose(pieces[-1, 3], pieces[0, 0])
    # The curve is nearer to the ellipse than the jittered points it was fitted to.
    ends = pieces[:, 0]
    f = np.sqrt(((ends[:, 0] - 40) / 22) ** 2 + ((ends[:, 1] - 50) / 31) ** 2)
    g = np.sqrt((((ellipse + jitter)[:, 0] - 40) / 22) ** 2 + (((ellipse + jitter)[:, 1] - 50) / 31) ** 2)
    assert np.abs(f - 1).mean() < np.abs(g - 1).mean()
    # A square keeps its corners to within the tolerance.
    side = np.linspace(0, 20, 41)[:-1]
    square = np.concatenate([np.column_stack([side, 0 * side]), np.column_stack([20 + 0 * side, side]),
                             np.column_stack([20 - side, 20 + 0 * side]), np.column_stack([0 * side, 20 - side])])
    assert curve(square)[1] <= CURVE_TOLERANCE
    assert curve(square[:5]) is None


def test_hidden_slices_of_the_home_series_alone_keep_nothing(bench):
    good = bench.variants["solid"]["trace"]
    measured = bench.variants["solid"][MEASURED].scores
    # A variant that predicts the hidden slices much better, and that no series judges: its
    # judges, on the held-back slices, see it exactly as they see the measured surface.
    alone = dataclasses.replace(
        good.scores, held=measured.held, between_slices_mm=0.5 * measured.between_slices_mm
    )
    bench.variants["solid"]["all"] = dataclasses.replace(good, name="all", scores=alone)
    try:
        said = bench.keep("solid", "all")
        assert said["kept"] == MEASURED and said["not_kept"] == "all"
        assert said["on_held_back_slices"]["counts_as"] == "no_independent_judge"
        assert said["on_held_back_slices"]["gains"] == ["hidden_slices"]
    finally:
        del bench.variants["solid"]["all"]


def test_a_helping_series_gives_half_its_slices_and_the_other_half_judges(case):
    from trasluz.bench.score import score

    half = build(case, [1], Recipe(views=["v2", "v3"]), shown_only=True)
    assert half.used == ("v1", "v2", "v3") and half.by_half == ("v2", "v3")
    scores = score(case, half)[1]
    # While the recipe is tried no series is a judge; on the held-back slices both are.
    assert scores.judges() == {} and set(scores.judges(held=True)) == {"v2", "v3"}
    whole = build(case, [1], Recipe(views=["v2", "v3"]))
    assert whole.by_half == () and score(case, whole)[1].judges(held=True) == {}
    # The same solid from fewer slices: still a surface of the solid, within a voxel of the other.
    apart = np.abs(off(half.meshes[1].points)).mean(), np.abs(off(whole.meshes[1].points)).mean()
    assert max(apart) < 1.5

    bench = Bench(case)
    bench.build(["solid"], "all", Recipe(views=["v2", "v3"]))
    said = bench.keep("solid", "all")
    if said["kept"] == "all":
        assert said["built_again_with_all_slices"] is True
        assert bench.variants["solid"]["all"].by_half == ()
        assert any(g.startswith("edges_in_a_judging_series") for g in said["on_held_back_slices"]["gains"])
    else:
        assert said["on_held_back_slices"]["counts_as"] in ("worse", "mixed", "no_independent_judge")


def test_a_structure_asked_for_alone_is_built_with_its_neighbour(case):
    # The solid cut in two across the body: an upper and a lower part that touch.
    def two(v: View) -> View:
        index = np.stack(np.meshgrid(*map(np.arange, v.labels.shape), indexing="ij"), -1).reshape(-1, 3)
        upper = (v.labels.index_to_patient(index)[:, 2] > CENTRE[2]).reshape(v.labels.shape)
        data = np.where((v.labels.data == 1) & upper, 2, v.labels.data).astype(v.labels.data.dtype)
        return View(v.id, v.image, v.labels.with_data(data), v.sequence)

    pair = Case(tuple(two(v) for v in case.views), {1: "lower", 2: "upper"})
    recipe = Recipe(views=["v2"])
    alone, both = build(pair, [2], recipe), build(pair, [1, 2], recipe)
    assert set(alone.meshes) == {2} and set(alone.fits_labels) == {2} and set(both.meshes) == {1, 2}
    assert np.array_equal(alone.meshes[2].points, both.meshes[2].points)
    # The two parts do not grow into each other: the upper one stays above the cut, to a voxel.
    assert alone.meshes[2].points[:, 2].min() > CENTRE[2] - 1.5


def test_two_variants_are_compared_part_by_part(bench):
    from trasluz.bench.score import PARTS

    said = bench.parts("solid", "trace")
    assert said["against"] == MEASURED and set(said["judging_series"]) == {"v2", "v3"}
    rows = [r for r in said["parts"] if not r.get("too_little_to_judge")]
    assert {r["part"] for r in said["parts"]} == set(PARTS) and rows
    for r in rows:
        gain = r["net"] - r["net_of_the_other"]
        assert abs(gain - r["difference"]) < 2e-3
        assert r["says"] == ("better" if gain >= r["counts_from"] else "worse" if -gain >= r["counts_from"] else "no_difference")
    # A series that had a part in one of the two is no judge of either.
    assert bench.parts("solid", "trace-v2")["judging_series"] == ["v3"]
    with pytest.raises(Refused):
        bench.parts("solid", "nothing")
