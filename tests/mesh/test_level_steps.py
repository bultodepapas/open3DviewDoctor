"""The parts under the levels of detail: collapses taken back, and distances measured again."""

import numpy as np
import pytest
from terraces import MODEL_MM, terraced

from trasluz import phantoms as ph
from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import (
    DisplayParameters,
    build_levels,
    build_meshes,
    decimate,
    distance,
    levels,
    mesh_stats,
)
from trasluz.mesh.decimate import Decimator
from trasluz.mesh.distance import LargestDistance, distance_to_surface, surface_samples
from trasluz.mesh.surface import TriangleMesh

MODEL = DisplayParameters(model_resolution_mm=MODEL_MM)


@pytest.fixture(scope="module")
def shells():
    fine, labels = terraced(ph.nested_shells)
    return build_meshes(labels, fine.table, MODEL)


@pytest.fixture(scope="module")
def blocks():
    """Blocks of five labels, with many lines and corners where three or more meet."""
    rng = np.random.default_rng(4)
    data = np.kron(rng.integers(0, 6, (6, 6, 6)), np.ones((5, 5, 5), int)).astype(np.int16)
    base = ph.sphere(3).table.structures[0]
    table = StructureTable(
        structures=[base.model_copy(update={"label": n, "key": f"s{n}"}) for n in range(1, 6)]
    )
    return build_meshes(Volume(data=data, affine=ph.make_grid(data.shape, (1, 1, 1))), table)


def _triangles(surface):
    return {tuple(t) for t in surface.triangles}


class _LooksEverywhere(Decimator):
    """Works out every choice again in every pass."""

    def _one_pass(self, tolerance):
        self._stale[:] = True
        return super()._one_pass(tolerance)


@pytest.mark.parametrize("most", [0.0, 0.3, 1.0])
@pytest.mark.parametrize("which", ["shells", "blocks"])
def test_looking_only_near_changes_gives_the_same_surface(request, monkeypatch, which, most):
    monkeypatch.setattr(decimate, "_MOST", most)
    shared = request.getfixturevalue(which).shared
    quick, slow = Decimator(shared), _LooksEverywhere(shared)
    for tolerance in (0.05, 0.2, 0.6):
        quick.run(tolerance)
        slow.run(tolerance)
        for name in ("triangles", "sides", "voxels"):
            assert np.array_equal(getattr(quick.surface(), name), getattr(slow.surface(), name))


# -- collapses taken back ----------------------------------------------------


@pytest.mark.parametrize("which", ["shells", "blocks"])
def test_undoing_everything_gives_the_surface_from_before(request, which):
    state = Decimator(request.getfixturevalue(which).shared)
    state.run(0.1)
    before = state.surface()
    state.run(0.4)
    assert len(state.surface().triangles) < len(before.triangles)
    state.undo(np.zeros(len(before.points)))
    after = state.surface()
    for name in ("triangles", "sides", "voxels"):
        assert np.array_equal(getattr(after, name), getattr(before, name))


def test_undoing_nothing_changes_nothing(shells):
    state = Decimator(shells.shared)
    state.run(0.4)
    before = state.surface()
    state.undo(np.full(len(before.points), 0.4))
    assert np.array_equal(state.surface().triangles, before.triangles)


def test_undoing_in_one_place_leaves_the_rest_alone(shells):
    points = shells.shared.points
    state = Decimator(shells.shared)
    state.run(0.4)
    before = state.surface()
    place = points[before.triangles[0, 0]]
    away = np.linalg.norm(points - place, axis=1)
    state.undo(np.where(away < 2.0, 0.05, 0.4))
    after = state.surface()
    assert len(after.triangles) > len(before.triangles)
    changed = np.array(list(_triangles(before) ^ _triangles(after)))
    kept = _triangles(before) & _triangles(after)
    assert len(kept) > len(before.triangles) / 2
    # Collapses made later on the same ground go too, so the change reaches past the 2 mm.
    # How far is a matter of the order of the collapses. The smoothing works in single
    # precision and its last digit differs between processors (4e-7 mm here), which decides
    # ties on this symmetric phantom: 96 triangles changed on an Apple processor, none beyond
    # half the extent, and 162 on a Ryzen 5 5500, one of them beyond it.
    assert np.mean(away[changed].min(axis=1) < away.max() / 2) > 0.95
    _assert_same_kind(after, shells.shared)


def test_undoing_places_on_seams_keeps_every_contact(blocks):
    points = blocks.shared.points
    state = Decimator(blocks.shared)
    state.run(0.5)
    fewest = len(state.surface().triangles)
    rng = np.random.default_rng(1)
    tolerance = np.full(len(points), 0.5)
    for _ in range(6):
        place = points[rng.integers(len(points))]
        tolerance[np.linalg.norm(points - place, axis=1) < 3.0] *= 0.1
        state.undo(tolerance)
        _assert_same_kind(state.surface(), blocks.shared)
    _assert_kept_collapses_stand(state)
    assert len(state.surface().triangles) > fewest


def _assert_kept_collapses_stand(state):
    """Done again in order from the start, each kept collapse meets the triangles it met then."""
    t = state._start._triangles.copy()
    for step in state._passes:
        for n, (removed, target) in enumerate(zip(step.removed, step.target, strict=True)):
            alive = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 2] != t[:, 0])
            star = np.flatnonzero(alive & (t == removed).any(axis=1))
            assert np.array_equal(star, np.sort(step.rows[step.by == n]))
            assert (t[star] == target).any()
            t[star] = np.where(t[star] == removed, target, t[star])
    alive = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 2] != t[:, 0])
    assert np.array_equal(alive, state._alive)
    assert np.array_equal(t[alive], state._triangles[alive])


def _assert_same_kind(after, before):
    """No sheet was joined, torn, doubled or flattened to nothing on the way from ``before``."""
    kinds = []
    for surface in (before, after):
        t = np.sort(surface.triangles, axis=1)
        assert len(np.unique(t, axis=0)) == len(t)
        edges = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [0, 2]]])
        edges, sheets = np.unique(edges, axis=0, return_counts=True)
        kinds.append((len(np.unique(t)) - len(edges) + len(t), set(sheets)))
    assert kinds[0] == kinds[1]
    p, t = after.points, after.triangles
    normal = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
    assert np.linalg.norm(normal, axis=1).min() > 1e-6


def test_a_run_can_follow_an_undo(shells):
    state = Decimator(shells.shared)
    state.run(0.2)
    state.undo(np.where(shells.shared.points[:, 0] > 0, 0.05, 0.2))
    before = len(state.surface().triangles)
    state.run(0.6)
    assert len(state.surface().triangles) < before


# -- distances measured again -------------------------------------------------


def _expected(mesh, full, bound):
    corners = full.points[full.triangles]
    side = np.linalg.norm(corners - np.roll(corners, -1, axis=1), axis=2).max()
    samples = surface_samples(mesh, side)[0]
    there, back = distance_to_surface(samples, full), distance_to_surface(full.points, mesh)
    places = np.concatenate([samples[there > bound], full.points[back > bound]])
    return max(there.max(), back.max()), places


@pytest.mark.parametrize("names", ["right", "wrong", "all the same"])
def test_measuring_again_agrees_with_measuring_everything(shells, names):
    """To within 1e-9 mm, for the largest distance and for the places above the bound."""
    rng = np.random.default_rng(5)
    key = next(iter(shells.meshes))
    full = shells.meshes[key].display
    state = Decimator(shells.shared)
    state.run(0.4)
    cut = state.surface()
    gap = LargestDistance(full)
    for step in range(6):
        if step in (2, 4):
            centre = cut.points[rng.integers(len(cut.points))]
            near = np.linalg.norm(cut.points - centre, axis=1) < 4.0
            state.undo(np.where(near, 0.1 / step, 0.4))
            cut = state.surface()
        rows = np.flatnonzero((cut.sides == 1).any(axis=1))
        used, triangles = np.unique(cut.triangles[rows], return_inverse=True)
        points = cut.points[used] * (1 + 0.0005 * step)
        if step == 5:  # one point far off, which no earlier limit knows about
            points[7] += 1.5
        mesh = TriangleMesh(points, triangles.reshape(-1, 3))
        number = {
            "right": cut.triangles[rows] @ np.array([1, 10**6, 10**12]),
            "wrong": rng.permutation(len(rows)),
            "all the same": np.zeros(len(rows), dtype=np.int64),
        }[names]
        for bound in (0.2, 0.6):
            largest, places = _expected(mesh, full, bound)
            found = gap.measure(mesh, number, bound)
            assert found.mm == pytest.approx(largest, abs=1e-9)
            assert {tuple(p) for p in found.places.round(6)} == {tuple(p) for p in places.round(6)}


def test_a_small_shift_of_every_triangle_is_followed(monkeypatch):
    """A sphere moved to one side and then to the other: the farthest place changes sides."""
    monkeypatch.setattr(distance, "_FIRST", 1)  # little is measured only to be sure
    p = ph.sphere(12)
    full = build_meshes(p.labels, p.table).meshes[p.table.structures[0].key].display
    gap = LargestDistance(full)
    for shift in (0.0, 0.03, -0.03, 0.05, -0.02, 0.0):
        mesh = TriangleMesh(full.points + [shift, 0.0, 0.0], full.triangles)
        # Not 0.02 itself: whether a shift of 0.02 lies beyond 0.02 is decided by rounding
        # (1e-15 mm), and differently on different processors.
        largest, places = _expected(mesh, full, 0.025)
        found = gap.measure(mesh, np.arange(len(mesh.triangles)), 0.025)
        assert found.mm == pytest.approx(largest, abs=1e-9)
        assert {tuple(p) for p in found.places.round(6)} == {tuple(p) for p in places.round(6)}


# -- the levels as a whole ----------------------------------------------------


def test_the_recorded_distance_is_the_measured_one(shells):
    for level in build_levels(shells, (0.5, 1.5))[1:]:
        for key, item in level.meshes.items():
            largest, _ = _expected(item.mesh, shells.meshes[key].display, np.inf)
            assert item.max_from_display_mm == pytest.approx(largest, abs=1e-9)


def test_the_number_of_threads_does_not_matter(shells, monkeypatch):
    many = build_levels(shells, (0.5, 1.5))
    monkeypatch.setenv("TRASLUZ_THREADS", "1")
    for one, other in zip(build_levels(shells, (0.5, 1.5)), many, strict=True):
        for key, item in one.meshes.items():
            assert np.array_equal(item.mesh.points, other.meshes[key].mesh.points)
            assert np.array_equal(item.mesh.triangles, other.meshes[key].mesh.triangles)
            assert item.max_from_display_mm == other.meshes[key].max_from_display_mm


def test_the_last_resort_keeps_the_finer_level(shells, monkeypatch):
    monkeypatch.setattr(levels, "_REACH", ())
    monkeypatch.setattr(levels, "_FIRST_SHARE", 3.0)  # far too much for either bound
    full, first, second = build_levels(shells, (0.3, 0.6))
    for level in (first, second):
        assert level.n_triangles <= full.n_triangles
        for item in level.meshes.values():
            assert item.max_from_display_mm <= level.bound_mm
            assert mesh_stats(item.mesh).watertight
