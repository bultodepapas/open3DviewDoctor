"""The share of a surface that lies on an edge of the image, on a disc whose edge is known."""

import numpy as np
import pytest

from trasluz.core.gates import Outcome
from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume
from trasluz.prepare import refine_labels
from trasluz.verify.image_edges import (
    _profiles,
    blur,
    check_edges,
    check_image_edges,
    edge_agreement,
    outline_points,
)

PIXEL, RADIUS, MIDDLE = 0.5, 11.0, 20.0
AFFINE = np.diag([PIXEL, PIXEL, 4.0, 1.0])


def around(extra=0.0) -> np.ndarray:
    n = np.arange(80) * PIXEL - MIDDLE
    return RADIUS + extra - np.hypot(*np.meshgrid(n, n, indexing="ij"))


def disc(noise=0.0, seed=0) -> Volume:
    data = np.repeat(np.clip(around() / PIXEL + 0.5, 0, 1)[:, :, None], 6, 2) * 100
    return Volume(
        (data + np.random.default_rng(seed).normal(0, noise, data.shape)).astype(np.float32), AFFINE
    )


def circle(extra=0.0):
    """Points and outward normals on a circle ``extra`` mm larger than the disc."""
    a = np.linspace(0, 2 * np.pi, 400, endpoint=False)
    out = np.stack([np.cos(a), np.sin(a), 0 * a], 1)
    points = [out * (RADIUS + extra) + [MIDDLE, MIDDLE, 4.0 * k] for k in range(6)]
    return np.concatenate(points), np.tile(out, (6, 1))


@pytest.mark.parametrize("noise", [0.0, 10.0])
def test_a_surface_on_the_edge_scores_and_one_beside_it_does_not(noise):
    right = edge_agreement(disc(noise), *circle())
    assert right.on_edge > 0.97
    assert right.displaced < 0.05
    assert right.offset_mm <= 0.25
    assert edge_agreement(disc(noise), *circle(1.2)).on_edge < 0.1


def test_normals_that_point_the_other_way_change_nothing():
    points, normals = circle()
    one, other = (edge_agreement(disc(5.0), points, n) for n in (normals, -normals))
    assert one.on_edge == pytest.approx(other.on_edge, abs=0.01)


def test_the_outline_of_a_label_map_crosses_halfway_between_pixels():
    solid = Volume((np.repeat(around()[:, :, None], 6, 2) > 0).astype(np.uint8), AFFINE)
    points, normals = outline_points(solid, 1)
    r = np.linalg.norm(points[:, :2] - MIDDLE, axis=1)
    assert np.abs(r - RADIUS).max() < PIXEL
    assert np.all((normals[:, :2] * (points[:, :2] - MIDDLE)).sum(1) > 0.8 * r)
    near = solid.with_data(np.abs(np.repeat(around()[:, :, None], 6, 2)).astype(np.float32))
    exact, _ = outline_points(solid, 1, near)
    assert np.abs(np.linalg.norm(exact[:, :2] - MIDDLE, axis=1) - RADIUS).max() < 0.02


def test_a_surface_that_follows_noise_is_not_confirmed_by_a_second_series():
    """There is no edge in either image. Every point goes to the steepest place of the first."""
    first, second = (
        Volume(np.random.default_rng(s).normal(0, 10, (80, 80, 6)).astype(np.float32), AFFINE)
        for s in (1, 2)
    )
    points, normals = circle()
    t = np.arange(-6, 7) * 0.25
    slope = _profiles(blur(first), points, normals, t)
    hugging = points + normals * t[slope.argmax(1)][:, None]
    own, other = (edge_agreement(image, hugging, normals) for image in (first, second))
    plain = edge_agreement(second, points, normals)
    assert own.on_edge > own.displaced + 0.2  # it looks good on the image it was drawn with
    assert other.on_edge < plain.on_edge + 0.08  # and nowhere else
    assert other.on_edge == pytest.approx(other.displaced, abs=0.08)


def test_refining_on_noise_finds_little_to_follow():
    noise = Volume(np.random.default_rng(1).normal(0, 10, (80, 80, 6)).astype(np.float32), AFFINE)
    start = Volume((np.repeat(around()[:, :, None], 6, 2) > 0).astype(np.uint8), AFFINE)
    done = refine_labels(noise, start, 1.5)
    assert done.record.structures[0].moved_mean_mm < 0.25 * PIXEL


def test_too_few_points_say_nothing():
    points, normals = circle()
    assert edge_agreement(disc(), points[:50], normals[:50]) is None
    assert edge_agreement(disc(), points + 500, normals) is None
    assert check_edges("x", None, None).outcome is Outcome.NOT_RUN


def test_a_second_series_can_only_lower_trust():
    good, bad = edge_agreement(disc(), *circle()), edge_agreement(disc(), *circle(1.2))
    assert check_edges("x", bad, good).outcome is Outcome.PASS
    assert check_edges("x", bad, good, bad, good).outcome is Outcome.PASS
    worse = check_edges("x", bad, good, good, bad)
    assert worse.outcome is Outcome.WARN
    assert worse.values["shown_outline_second_series_on_edge"] < 0.1


def test_an_outline_that_was_not_moved_is_measured_and_not_compared():
    """The second map is 2 mm too large. Only an outline that was moved is held against the first."""
    solid, small = (
        Volume((np.repeat(around(e)[:, :, None], 6, 2) > 0).astype(np.uint8), AFFINE) for e in (2.0, 0.0)
    )
    image, near = disc(5.0), solid.with_data(np.full(solid.shape, PIXEL / 2, np.float32))
    names = {n: "disc" for n in ("clinical_name", "name_en", "name_es")}
    table = StructureTable(structures=[Structure(label=1, key="disc", model="phantom", **names)])
    judge = (disc(5.0, seed=1), np.eye(4))
    (moved,) = check_image_edges(image, small, solid, near, table, 1.5, judge)
    (kept,) = check_image_edges(image, small, solid, near, table, 1.5, judge, keep={1})
    assert (moved.outcome, kept.outcome) == (Outcome.WARN, Outcome.PASS)
    assert "model_outline_on_edge" not in kept.values
    assert kept.values["shown_outline_on_edge"] == moved.values["shown_outline_on_edge"]
    assert "shown_outline_second_series_on_edge" in kept.values
