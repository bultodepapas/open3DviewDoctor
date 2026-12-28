"""Synthetic checks of acquired-plane observations and the shared deformation field."""

import numpy as np
import pytest
from round3_fit import anchors, deform, profiles, sections, solve
from scipy.special import erf

from trasluz.core.volume import Volume
from trasluz.mesh.surface import TriangleMesh, signed_volume_mm3
from trasluz.verify.image_edges import blur

SETTINGS = {"search_mm": 1.6, "support": "parallel_profiles", "disc_weight": 0.75}
RECIPE = {"grid": 2, "spring": 0.14, "tether": 0.12, "limit": 0.25}


@pytest.fixture
def oblique():
    affine = np.diag([0.5, 0.25, 4.5, 1.0])
    affine[:3, :3] = np.array([[1, 0, 0], [0, 0.8, -0.6], [0, 0.6, 0.8]]) @ affine[:3, :3]
    affine[:3, 3] = [-3, 5, 10]
    image = Volume(np.zeros((64, 64, 3), dtype=np.float32), affine)
    matrix = np.array([[0, -1, 0, 2], [1, 0, 0, 5], [0, 0, 1, -6], [0, 0, 0, 1.0]])
    indices = [[12, 10, 0.5], [12, 30, 0.5], [20, 10, 1.5]]
    points = (image.index_to_patient(indices) - matrix[:3, 3]) @ matrix[:3, :3]
    return TriangleMesh(points, [[0, 1, 2]]), image, matrix


def test_oblique_intersection_and_registered_normal(oblique):
    mesh, image, matrix = oblique
    (segment,) = sections(mesh, image, matrix)
    xy, n, direction, projection, span = segment
    # The intersection goes from (16, 10) to (16, 20) on plane 1.
    np.testing.assert_allclose(xy, [[16, 15, 1]])
    np.testing.assert_allclose(span, [2.5])
    np.testing.assert_allclose(direction, [[1, 0]], atol=1e-12)
    expected = np.array([[4.5, 0, -4]]) / np.hypot(4.5, 4)
    np.testing.assert_allclose(projection, expected[:, 0])
    np.testing.assert_allclose(n, expected @ image.direction.T @ matrix[:3, :3])


def test_oblique_anchor_back_in_mesh_frame(oblique):
    mesh, image, matrix = oblique
    image.data[17:, :, 1] = 1
    d, weight = profiles(blur(image), np.array([[16, 15, 1]]), np.array([[1, 0]]), SETTINGS)
    assert d[0] > 0 and weight[0] > 0.95
    key = "intervertebral_disc_1"
    rows, stats = anchors({key: mesh}, [("test", image, matrix, 0.5)], SETTINGS)
    assert stats["test"][key]["used"] == 1
    (row,) = rows
    np.testing.assert_allclose(row[:3], np.array([0.25, 0.25, 0.5]) @ mesh.points)
    np.testing.assert_allclose(row[3:6], mesh.point_normals()[0])
    assert row[6] == pytest.approx(d[0] * 4.5 / np.hypot(4.5, 4))
    assert row[7] == pytest.approx(weight[0] * 2.5 * 0.5 * SETTINGS["disc_weight"])


def test_flat_image_yields_no_anchors_or_motion(oblique):
    mesh, image, matrix = oblique
    rows, stats = anchors({"part": mesh}, [("test", image, matrix, 1.0)], SETTINGS)
    assert stats["test"]["part"] == {"segments": 1, "used": 0, "length_mm": 0.0}
    assert rows.shape == (0, 8)
    movement, density = solve(mesh.points, rows, **RECIPE)
    np.testing.assert_array_equal(movement, np.zeros_like(mesh.points))
    np.testing.assert_array_equal(density, np.zeros(len(mesh.points)))


@pytest.mark.parametrize("factor", [-1.0, 1.2])
def test_reject_reflection_or_scaling(oblique, factor):
    mesh, image, matrix = oblique
    matrix[:3, 0] *= factor
    with pytest.raises(ValueError, match="rigid"):
        anchors({"part": mesh}, [("test", image, matrix, 1.0)], SETTINGS)


def profile_image(curve):
    x = np.arange(80) * 0.1 - 4
    data = np.zeros((80, 80, 3), dtype=np.float32)
    data[:, :, 1] = curve(x)[:, None]
    # Adjacent planes carry a contradictory edge.
    data[:, :, 0] = data[:, :, 2] = 100 * erf((x[:, None] + 0.7) / 0.22)
    return Volume(data, np.diag([0.1, 0.1, 4, 1]))


@pytest.mark.parametrize("support", ["single", "parallel_profiles"])
@pytest.mark.parametrize("contrast", [1, -1])
def test_signed_peak_tracks_direction_independently_of_contrast(support, contrast):
    image = profile_image(lambda x: contrast * erf((x - 0.5) / 0.22))
    xy = np.array([[40, 32, 1], [40, 32, 1]], dtype=float)
    direction = np.array([[1, 0], [-1, 0]])
    d, weight = profiles(image, xy, direction, {**SETTINGS, "support": support})
    np.testing.assert_allclose(d, [0.5, -0.5], atol=0.03)
    assert np.all(weight > 0.95)


def test_reject_double_edge_and_truncated_profiles():
    xy = np.array([[40, 32, 1]], dtype=float)
    direction = np.array([[1, 0]])
    stripe = profile_image(lambda x: np.exp(-((x / 0.4) ** 2)))
    _, weight = profiles(stripe, xy, direction, SETTINGS)
    assert weight[0] < 0.05
    outside = profile_image(lambda x: erf((x + 3.8) / 0.22))
    _, weight = profiles(outside, np.array([[2, 32, 1]]), direction, SETTINGS)
    assert weight[0] == 0


@pytest.fixture
def tetra():
    return TriangleMesh(
        [[0, 0, 0], [8, 0, 0], [0, 8, 0], [0, 0, 8]],
        [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]],
    )


def test_no_first_order_volume_change_under_nonuniform_forces(tetra):
    # Two nearby pieces must each retain volume even if the forces have opposite signs.
    pieces = [tetra, TriangleMesh(tetra.points + [9, 0, 0], tetra.triangles)]
    points = np.vstack([piece.points for piece in pieces])
    target = np.array([0.1, 0.15, 0.03, 0.08])
    rows = np.column_stack(
        [points, np.tile(tetra.point_normals(), (2, 1)), np.r_[target, -target], np.full(8, 100)]
    )
    delta, _ = solve(points, rows, meshes=dict(zip(("a", "b"), pieces, strict=True)), **RECIPE)
    for piece, movement in zip(pieces, np.split(delta, 2), strict=True):
        assert 0.01 < np.max(np.linalg.norm(movement, axis=1)) < RECIPE["limit"]
        epsilon = 1e-4
        plus = TriangleMesh(piece.points + epsilon * movement, piece.triangles)
        minus = TriangleMesh(piece.points - epsilon * movement, piece.triangles)
        derivative = (signed_volume_mm3(plus) - signed_volume_mm3(minus)) / (2 * epsilon)
        assert abs(derivative) < 1e-7


def test_recover_translation_and_bound_large_motion(tetra):
    # Three orthogonal observations at each vertex fully determine a translation.
    target = np.array([0.1, -0.08, 0.05])
    rows = np.column_stack(
        [
            np.repeat(tetra.points, 3, axis=0),
            np.tile(np.eye(3), (4, 1)),
            np.tile(target, 4),
            np.full(12, 1000),
        ]
    )
    model, weights = deform({"part": tetra}, rows, RECIPE)
    np.testing.assert_allclose(model["part"].points, tetra.points + target, atol=0.001)
    np.testing.assert_array_equal(model["part"].triangles, tetra.triangles)
    assert np.all(weights["part"] > 0)

    rows[:, 6] *= 20
    model, _ = deform({"part": tetra}, rows, RECIPE)
    length = np.linalg.norm(model["part"].points - tetra.points, axis=1)
    assert 0.2 < length.max() <= RECIPE["limit"] + 1e-6
