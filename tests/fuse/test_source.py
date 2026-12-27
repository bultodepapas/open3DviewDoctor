"""A whole structure from another series. The truth is a formula: a tilted rod and a ball."""

import numpy as np
import pytest

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume
from trasluz.fuse.companions import Companion, FuseRecord, StructureFuse
from trasluz.fuse.register import Registration
from trasluz.fuse.source import choose_sources, length_of, shapes_from

ROD, BALL = 1, 2
#: The rod runs 60 mm along the body (S), leans to the left, and is an ellipse across.
HALF, LEAN, RADII = 30.0, 0.3, (6.0, 9.0)


def solid(p: np.ndarray) -> np.ndarray:
    x, y, z = np.moveaxis(p, -1, 0)
    rod = (np.hypot((x - 12 - LEAN * z) / RADII[0], y / RADII[1]) <= 1) & (np.abs(z) <= HALF)
    ball = ((p - [-18, 0, 0]) ** 2).sum(-1) <= 10**2
    return np.where(rod, ROD, np.where(ball, BALL, 0)).astype(np.uint8)


def seen(axis: int, motion=None, pixel=0.75, interval=4.5) -> Volume:
    order = [a for a in range(3) if a != axis] + [axis]
    shape = (112, 112, 19)
    affine = np.eye(4)
    affine[:3, :3] = np.eye(3)[:, order] * [pixel, pixel, interval]
    affine[:3, 3] = -affine[:3, :3] @ ((np.array(shape) - 1) / 2)
    ijk = np.stack(np.meshgrid(*map(np.arange, shape), indexing="ij"), -1)
    p = ijk @ affine[:3, :3].T + affine[:3, 3]
    if motion is not None:  # from the first series to this one; the solid is defined in the first
        back = np.linalg.inv(motion)
        p = p @ back[:3, :3].T + back[:3, 3]
    return Volume(solid(p), affine)


def table() -> StructureTable:
    rows = []
    for label, key in ((ROD, "rod"), (BALL, "ball")):
        names = {n: key for n in ("clinical_name", "name_en", "name_es")}
        rows.append(Structure(label=label, key=key, model="phantom", **names))
    return StructureTable(structures=rows)


def moved() -> np.ndarray:
    out = np.eye(4)
    out[:3, 3] = [1.0, -2.0, 1.5]
    return out


def case(apart=8.0, covered=1.0, limit=2.1):
    sagittal, axial = seen(0), seen(2, moved())
    found = {"ax": Registration(moved(), True, "ok", 0.1, 2.7, 0.0)}
    companion = Companion("ax", axial.with_data(axial.data.astype(np.float32)), axial)
    rows = [
        StructureFuse(label=v, stack_id="ax", covered=covered, apart_mm=apart, offered=apart <= limit)
        for v in (ROD, BALL)
    ]
    return sagittal, companion, found, FuseRecord(limit_mm=limit, series=[], structures=rows)


def test_the_length_of_a_leaning_rod():
    direction, elongation = length_of(seen(2), ROD)
    expected = np.array([LEAN, 0, 1]) / np.hypot(LEAN, 1)
    assert abs(direction @ expected) > np.cos(np.deg2rad(3))
    assert elongation > 3
    assert length_of(seen(2), BALL)[1] < 1.1


def test_only_a_long_structure_cut_across_by_the_other_series_changes_its_source():
    sagittal, companion, found, record = case()
    rod, ball = choose_sources(sagittal, [companion], found, record)
    assert (rod.label, rod.stack_id) == (ROD, "ax")
    assert rod.other_deg < 20
    assert rod.chosen_deg > 70
    assert (ball.stack_id, ball.reason) == (None, "not clearly longer one way")


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"apart": 1.0}, "the two series agree"),
        ({"covered": 0.8}, "the other series does not cover it"),
    ],
)
def test_the_chosen_series_stays_when_a_condition_fails(changes, reason):
    sagittal, companion, found, record = case(**changes)
    rod = choose_sources(sagittal, [companion], found, record)[0]
    assert (rod.stack_id, rod.reason) == (None, reason)


def test_nothing_changes_when_the_chosen_series_already_cuts_it_across():
    _, companion, found, record = case()
    rod = choose_sources(seen(2), [companion], found, record)[0]
    assert (rod.stack_id, rod.reason) == (None, "the chosen series cuts it across")


def test_a_refused_registration_gives_no_source():
    sagittal, companion, _, record = case()
    refused = {"ax": Registration(moved(), False, "halves_disagree", 3.0, 2.7, 0.0)}
    assert choose_sources(sagittal, [companion], refused, record)[0].stack_id is None


def test_the_shape_arrives_where_the_structure_lies_in_the_chosen_series():
    _, companion, found, _ = case()
    got = shapes_from(companion, [ROD], table(), found["ax"], model_mm=None)
    assert set(got) == {ROD}
    shape = got[ROD]
    assert shape.check.passed and shape.stack_id == "ax"
    assert shape.voxel_mm == pytest.approx((0.75, 0.75, 4.5))
    # The side wall only: where the ends lie is unknown within a slice interval.
    p = shape.mesh.points[np.abs(shape.mesh.points[:, 2]) < HALF - 5]
    off = np.hypot((p[:, 0] - 12 - LEAN * p[:, 2]) / RADII[0], p[:, 1] / RADII[1]) - 1
    assert np.abs(off * min(RADII)).mean() < 0.4
    expected = np.pi * RADII[0] * RADII[1] * 2 * HALF
    assert shape.volume_mm3 == pytest.approx(expected, rel=0.08)
