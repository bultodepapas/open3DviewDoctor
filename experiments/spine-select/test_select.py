"""The judges on invented pictures, where the true surface is known by construction.

    .venv/bin/python -m pytest experiments/spine-select

A ball and a box, brighter than what is around them, in three invented series; a second body with a much
stronger edge lies beside them.
"""

from functools import cache

import _paths  # noqa: F401
import numpy as np
import pytest
from measures import REFERENCE, auc, contrast, cut, edge_shares, owned_sums, signed, v10
from rules import Frozen, Person, best
from scipy import ndimage
from subject import every_second
from truths import Against, overlaps, signed_distance

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh
from trasluz.mesh.voxelise import revoxelise
from trasluz.simulate.shapes import ball, box

INSIDE, AROUND, OTHER = 300.0, 100.0, 900.0
CENTRE = np.array([0.0, 0.0, 0.0])
KEY = "vertebrae_L1"


def body(kind: str, grow: float = 0.0) -> TriangleMesh:
    if kind == "ball":
        return ball(CENTRE, 14.0 + grow, 64)
    if kind == "box28":
        return split(box(CENTRE, (26.0, 28.0, 24.0)))
    return split(box(CENTRE, np.array([26.0, 22.0, 24.0]) + 2 * grow))


def split(mesh: TriangleMesh, times: int = 5) -> TriangleMesh:
    """Each triangle into four, for judges that read at the corners."""
    p, t = mesh.points, mesh.triangles
    for _ in range(times):
        side = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
        pair, place = np.unique(side, axis=0, return_inverse=True)
        a, b, c = place.reshape(3, -1) + len(p)
        p = np.concatenate([p, p[pair].mean(1)])
        t = np.concatenate([np.stack(x, 1) for x in ((t[:, 0], a, c), (t[:, 1], b, a), (t[:, 2], c, b), (a, b, c))])
    return TriangleMesh(p, t)


def pushed(mesh: TriangleMesh, mm) -> TriangleMesh:
    return TriangleMesh(mesh.points + np.asarray(mm), mesh.triangles)


def wall(gap: float) -> TriangleMesh:
    """A plate beside the body, ``gap`` mm from it."""
    return box(CENTRE + [0, 14 + gap + 4, 0], (60.0, 8.0, 60.0))


@cache
def picture(kind: str, axis: int, beside: float | None = None, noise: float = 8.0, dark: bool = False) -> Volume:
    """Pixels of 0.6 mm, slices 4 mm apart along ``axis``; averaged over a finer grid within a slice."""
    order = [a for a in range(3) if a != axis] + [axis]
    size = np.array([0.6, 0.6, 4.0])
    shape = np.array([100, 100, 13])
    affine = np.eye(4)
    affine[:3, :3] = np.eye(3)[:, order] * size
    if np.linalg.det(affine[:3, :3]) < 0:
        affine[:3, 0] *= -1
    affine[:3, 3] = -affine[:3, :3] @ ((shape - 1) / 2 + [0.21, 0.37, 0.13])
    fine = affine.copy()
    fine[:3, :2] /= 3
    fine[:3, 3] = affine[:3, :3] @ [-1 / 3, -1 / 3, 0] + affine[:3, 3]
    grid = Volume(np.zeros((300, 300, 13), np.uint8), fine)
    value = np.full(grid.shape, AROUND)
    value[revoxelise(body(kind), grid)] = -100.0 if dark else INSIDE
    if beside is not None:
        value[revoxelise(wall(beside), grid)] = OTHER
    value = value.reshape(100, 3, 100, 3, 13).mean((1, 3))
    value = ndimage.gaussian_filter(value, [0.8, 0.8, 0])
    return Volume((value + np.random.default_rng(axis).normal(0, noise, value.shape)).astype(np.float32), affine)


def judged(views: dict, beside=None, kind="ball", rule=None, dark=False) -> Person:
    """The JSON that run_subjects would write, for one invented structure."""
    raw = {"v10": {}, "signed": {}, "edges": {}}
    for slot, axis in {"home": 0, "t1": 0, "stir": 1, "ax1": 2}.items():
        image = picture(kind, axis, beside, dark=dark)
        found = v10(views, image, np.eye(4), 3.6)
        raw["v10"][slot] = {str(p): r for p, r in found.items()}
        raw["signed"][slot] = {
            k: {str(i): r for i, r in rows.items()} for k, rows in signed(views, image, np.eye(4), 3.6).items()
        }
        raw["edges"][slot] = edge_shares(views, image, np.eye(4))
    facts = {t: {"roughness_pct": 0.0, "moved_mean": 0.5} for t in views}
    return Person({"raw": raw, "structures": {KEY: {"group": "vertebrae", "tags": facts}}}, rule or Frozen())


@pytest.mark.parametrize("kind", ["ball", "box"])
@pytest.mark.parametrize("off", ["pushed", "grown", "shrunk"])
def test_every_judge_prefers_the_true_surface(kind, off):
    true = body(kind)
    wrong = {"pushed": pushed(true, [0.9, 0.9, 0.9]), "grown": body(kind, 1.2), "shrunk": body(kind, -1.2)}[off]
    judges = ("j1", "j2", "j3", "j5", "j6a", "j6b", "j7", "j8")
    person = judged({REFERENCE: {KEY: wrong}, "true": {KEY: true}}, kind=kind)
    assert {j: getattr(person, j)(KEY)[0] for j in judges} == dict.fromkeys(judges, "true")
    person = judged({REFERENCE: {KEY: true}, "wrong": {KEY: wrong}}, kind=kind)
    assert {j: getattr(person, j)(KEY)[0] for j in judges} == dict.fromkeys(judges, REFERENCE)


def test_a_stronger_edge_beside_it_takes_in_the_v10_statistic_and_not_the_owned_edge():
    """A box whose own face is met by a plate of the opposite step, 1.6 mm away. The candidate lies on the plate."""
    true, on_plate = box(CENTRE, (26, 28, 24)), box(CENTRE + [0, 0.8, 0], (26, 29.6, 24))
    views = {REFERENCE: {KEY: true}, "trap": {KEY: on_plate}}
    person = judged(views, beside=1.6, kind="box28")
    rows = person.said["raw"]["signed"]["t1"][KEY]
    middle = rows[str(sorted(map(int, rows))[len(rows) // 2])]
    share = {t: middle[t]["owned"][0][1] / middle[t]["owned"][0][0] for t in views}
    assert share[REFERENCE] > share["trap"] + 0.15
    assert person.j7(KEY)[0] == REFERENCE and person.j8(KEY)[0] == REFERENCE


def test_owned_edges_do_not_ask_which_side_is_brighter():
    true = body("ball")
    for dark in (False, True):
        person = judged({REFERENCE: {KEY: body("ball", 1.2)}, "true": {KEY: true}}, dark=dark)
        assert person.j7(KEY)[0] == person.j8(KEY)[0] == "true"


def test_the_sign_of_an_edge():
    """With the right sign a step is found, with the wrong one it is not."""
    from round3_linecheck import _gradient

    image, mesh = picture("ball", 2, noise=0.0), body("ball")
    pitch = np.array(image.spacing[:2])
    uv, n, w = cut(image.patient_to_index(mesh.points), mesh.triangles, 6, pitch)
    assert contrast(image.data[:, :, 6], uv, n, pitch) < 0  # darker outside
    gradient = _gradient(image.data[:, :, 6], pitch)
    mm, right, _ = owned_sums(*gradient, uv, n, w, pitch, -1.0)
    assert right / mm > 0.95 and owned_sums(*gradient, uv, n, w, pitch, 1.0)[1] / mm < 0.05


def test_owned_sums_equal_the_original_where_every_edge_has_the_right_sign():
    """Without noise and without a neighbour the only slopes are the body's own."""
    from round3_linecheck import _gradient, _profiles, _sample, _segments

    image = picture("ball", 2, noise=0.0)
    pitch, gradient = np.array(image.spacing[:2]), _gradient(image.data[:, :, 6], np.array(image.spacing[:2]))
    for mesh in (body("ball"), body("ball", 0.4), pushed(body("ball"), [0.7, -0.4, 0])):
        xyz = image.patient_to_index(mesh.points)
        old = _profiles(*gradient, *_sample(*_segments(xyz, mesh.triangles, 6), pitch), pitch)
        new = owned_sums(*gradient, *cut(xyz, mesh.triangles, 6, pitch), pitch, -1.0)
        assert new == pytest.approx(old[[0, 3, 4]], rel=0.01, abs=0.3)


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_normals_of_a_cut_point_outwards(axis):
    image, mesh = picture("ball", axis), body("ball")
    uv, n, w = cut(image.patient_to_index(mesh.points), mesh.triangles, 5, np.array(image.spacing[:2]))
    out = uv - np.average(uv, axis=0, weights=w)
    assert ((out * n).sum(1) > 0).all()
    height = 14.0**2 - (image.index_to_patient([0, 0, 5])[axis]) ** 2
    assert w.sum() == pytest.approx(2 * np.pi * np.sqrt(height), rel=0.01)


def test_auc():
    one = np.ones(4)
    assert auc(np.array([0, 1, 2, 3.0]), np.array([4, 5, 6, 7.0]), one, one) == 1
    assert auc(np.array([1, 1, 1, 1.0]), np.array([1, 1, 1, 1.0]), one, one) == 0.5
    assert auc(np.array([0, 1, 2, 3.0]), np.array([0, 1, 2, 9.0]), one, np.array([0, 0, 0, 1.0])) == 1


def test_distance_and_noise_against_a_known_truth():
    truth, near = body("ball"), body("ball", 0.5)
    got = Against(truth, truth).of(near)
    assert got["mean"] == pytest.approx(0.5, abs=0.02) and got["outward"] == pytest.approx(0.5, abs=0.02)
    assert got["max"] < 0.55 and got["covered"] == 1
    assert np.std(got["parts"]) < 0.02


def test_overlap_is_seen():
    a = body("ball")
    assert overlaps("a", a, {"a": a, "b": wall(1.0)})["corners"] == 0
    found = overlaps("a", a, {"a": a, "b": wall(-2.0)})
    assert found["neighbours"] == 1 and found["deepest_mm"] == pytest.approx(2.0, abs=0.1)
    assert signed_distance(np.zeros((1, 3)), a)[0] < 0


def test_every_second_slice_keeps_its_place():
    image = picture("ball", 1)
    for phase in (0, 1):
        half = every_second(image, phase)
        assert np.allclose(half.index_to_patient([3, 4, 2]), image.index_to_patient([3, 4, 4 + phase]))
        assert np.array_equal(half.data[:, :, 2], image.data[:, :, 4 + phase])


def test_nothing_chosen_without_a_clear_gain():
    assert best({"a": 0.01, "b": None}, 0.02) == REFERENCE
    assert best({"a": 0.03, "b": 0.05}, 0.02) == "b"
