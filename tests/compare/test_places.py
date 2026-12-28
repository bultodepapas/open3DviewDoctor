"""Where two surfaces are farthest apart. The bumps, their places and their heights are defined here."""

from __future__ import annotations

import numpy as np
import pytest

from trasluz.compare.places import NOT_COMPARABLE, farthest, main
from trasluz.mesh import TriangleMesh


def plate(heights=None, size=40, z=0.0):
    """A flat square with a corner every millimetre, some corners raised to a height."""
    x, y = np.meshgrid(np.arange(size + 1.0), np.arange(size + 1.0), indexing="ij")
    points = np.column_stack([x.ravel(), y.ravel(), np.full(x.size, z)])
    for (i, j), height in (heights or {}).items():
        points[i * (size + 1) + j, 2] += height
    a = (np.arange(size)[:, None] * (size + 1) + np.arange(size)).ravel()
    b, c, d = a + size + 1, a + size + 2, a + 1
    return TriangleMesh(points, np.vstack([np.column_stack([a, b, c]), np.column_stack([a, c, d])]))


def found(places):
    return [(tuple(np.round(p.point, 3).tolist()), round(p.mm, 3), p.on) for p in places]


def test_the_highest_bump_first_then_the_others():
    a, b = plate(), plate({(10, 10): 3.0, (30, 12): 1.5, (20, 32): -2.0})
    places = farthest(a, b, side_mm=1.5)
    assert found(places) == [
        ((10.0, 10.0, 3.0), 3.0, "b"), ((20.0, 32.0, -2.0), 2.0, "b"), ((30.0, 12.0, 1.5), 1.5, "b"),
    ]  # fmt: skip


def test_both_directions_are_measured():
    """A piece that is missing from the second is far from it, though all of the second is on the
    first. The far corner of the first lies 20 mm beyond the edge of the second, each way."""
    a, b = plate(size=40), plate(size=20)
    place = farthest(a, b, side_mm=1.5)[0]
    assert found([place]) == [((40.0, 40.0, 0.0), pytest.approx(20 * np.sqrt(2), abs=1e-3), "a")]
    assert farthest(b, a, side_mm=1.5)[0].on == "b"


def test_the_side_of_a_bump_is_not_a_second_place():
    """A cone 16 mm wide: its slope is far from the other surface too, more than 5 mm from the tip."""
    cone = {(i, j): max(0.0, 4 - np.hypot(i - 20, j - 20) / 2) for i in range(41) for j in range(41)}
    places = farthest(plate(), plate(cone), side_mm=1.5)
    assert found(places)[0] == ((20.0, 20.0, 4.0), 4.0, "b")
    assert all(p.mm > 3.5 for p in places) and len(places) == 1


def test_two_bumps_closer_than_asked_are_one_place():
    b = plate({(10, 10): 3.0, (13, 10): 2.0})
    assert len(farthest(plate(), b, side_mm=1.5, apart_mm=5.0)) == 1
    assert len(farthest(plate(), b, side_mm=1.5, apart_mm=2.0)) == 2


def test_no_more_than_asked_and_none_where_nothing_changed():
    b = plate({(5 + 10 * i, 5 + 10 * j): 1.0 + i + 0.1 * j for i in range(4) for j in range(4)})
    assert len(farthest(plate(), b, side_mm=1.5, most=3)) == 3
    assert farthest(plate(), plate(), side_mm=1.5) == []


def test_two_runs_of_different_images_are_not_measured(tmp_path, capsys):
    """The two folders hold no images at all, so nothing says that they are of one exam."""
    runs = ["--runs", str(tmp_path / "a"), str(tmp_path / "b")]
    assert main(["a.glb", "b.glb", "block", "1.5", *runs]) == NOT_COMPARABLE
    assert capsys.readouterr().out == ""
