"""Hold-out errors by region: on a made-up vertebra whose body, arch and canal are boxes and a rod."""

from __future__ import annotations

import numpy as np
import pytest

from trasluz.mesh import TriangleMesh
from trasluz.modeler import holdout, regions
from trasluz.modeler.rundir import RunFolder
from trasluz.modeler.workspace import Modelling
from trasluz.phantoms.generate import Item, render
from trasluz.phantoms.grids import make_grid
from trasluz.phantoms.shapes import Box, BoxUnion, Cylinder
from trasluz.run import run_study

#: LPS mm. The body lies in front of y = 5, where the canal begins.
VERTEBRA = BoxUnion((
    Box((0, -10, 0), (40, 30, 32)),
    Box((12, 12.5, 0), (8, 15, 32)), Box((-12, 12.5, 0), (8, 15, 32)),
    Box((0, 23, 0), (32, 6, 32)), Box((0, 30, 0), (8, 8, 32)),
))  # fmt: skip


def finished(folder, items):
    grid = (70, 90, 15)
    phantom = render("vertebra", items, grid, make_grid(grid, (1.0, 1.0, 4.0)))
    phantom.save(folder / "phantom")
    done = run_study(
        folder / "phantom/image.nii.gz", folder / "run",
        labels_path=folder / "phantom/labels.nii.gz", table_path=folder / "phantom/structures.json",
    )  # fmt: skip
    assert done.status == "complete"
    return RunFolder(folder / "run")


@pytest.fixture(scope="module")
def spine(tmp_path_factory):
    canal = Cylinder((0, 12.5, 0), (0, 0, 1), 7, 52)
    items = [Item("vertebrae_L3", VERTEBRA, 100.0), Item("spinal_canal", canal, 200.0)]
    return finished(tmp_path_factory.mktemp("regions"), items)


def test_the_regions_are_where_the_solid_has_them(spine):
    found, e = regions.of_vertebra(spine, "vertebrae_L3"), spine.evidence("vertebrae_L3")
    own = np.argwhere(e.mask.data)
    x, y, _ = e.mask.index_to_patient(own).T
    body, arch, left, right = (found[n][tuple(own.T)] for n in regions.NAMES)
    clear = np.abs(y - 5) > 1.5  # the canal's round front wall is not one plane
    assert np.array_equal(body[clear], (y < 5)[clear]) and np.array_equal(arch, ~body)
    clear = np.abs(x) > 1
    assert np.array_equal(left[clear], (x > 0)[clear])  # LPS: the patient's left is +x
    assert np.array_equal(right, ~left)


def test_without_a_canal_or_a_vertebra_there_is_no_answer(spine, tmp_path):
    assert regions.of_vertebra(spine, "spinal_canal") is None
    alone = finished(tmp_path, [Item("vertebrae_L3", VERTEBRA, 100.0)])
    assert regions.of_vertebra(alone, "vertebrae_L3") is None


@pytest.mark.parametrize(
    ("where", "wrong", "right_"),
    [
        (lambda p: p[:, 1] > 24, {"arch", "left", "right"}, {"body"}),
        (lambda p: (p[:, 0] > 17) & (p[:, 1] < 0), {"body", "left"}, {"arch", "right"}),
    ],
)
def test_an_error_is_found_in_the_region_it_is_in(spine, where, wrong, right_):
    e, mesh = spine.evidence("vertebrae_L3"), spine.measured("vertebrae_L3")
    found = regions.of_vertebra(spine, "vertebrae_L3")
    out = np.where(where(mesh.points)[:, None], np.sign(mesh.points) * [3.0, 3.0, 0], 0)
    spoilt = TriangleMesh(mesh.points + out, mesh.triangles)
    for phase in holdout.PHASES:
        good, bad = (holdout.region_scores(m, e, phase, found) for m in (mesh, spoilt))
        assert set(good) == set(regions.NAMES)
        for name in wrong:
            assert bad[name].error_mm > good[name].error_mm + 0.2
        for name in right_:
            assert bad[name].error_mm == pytest.approx(good[name].error_mm, abs=0.02)


def test_one_region_that_holds_everything_gives_the_usual_figure(spine):
    e, mesh = spine.evidence("vertebrae_L3"), spine.measured("vertebrae_L3")
    # The usual figure also counts hidden slices past the ends, where the structure has no outline.
    whole = {"body": np.ones(e.mask.shape, dtype=bool)}
    k = holdout.hidden_slices(e, 0)
    (only,) = holdout.region_scores(mesh, e, 0, whole).values()
    assert only.error_mm == pytest.approx(holdout.score(mesh, e, 0).error_mm)
    assert only.slices == e.mask.data[:, :, k].any(axis=(0, 1)).sum()


def test_a_test_remembers_its_regions(spine, tmp_path):
    ids = {"s1": "vertebrae_L3", "s2": "spinal_canal"}
    work = Modelling.create(tmp_path / "w", spine, ids, made_by="t", opened_by="t")
    work.hold_out("s1", [{"name": "rebuild"}])
    work.hold_out("s2", [{"name": "rebuild"}])
    first, second = Modelling(work.folder, spine).state.tests
    assert set(first.regions) == set(regions.NAMES) and not second.regions
    ours, theirs = zip(*first.regions.values(), strict=True)
    assert min(ours) > 0 and min(theirs) > 0
    # An older workspace kept one figure for the pipeline. It is worked out again, once.
    path = work.folder / "holdout.json"
    path.write_text('{"s1": [0.5, 6]}')
    work.hold_out("s1", [{"name": "rebuild"}])
    assert work.state.tests[-1].regions == first.regions
