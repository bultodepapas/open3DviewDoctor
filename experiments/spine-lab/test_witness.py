"""A phantom with a planar edge, uneven tessellation and a known rigid transform."""

import json

import numpy as np
import pytest
from witness import _sample, evaluate, summarize

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh


def plane(extra=0.0):
    # A thin strip on one side has as many triangles as the other 90% of the sheet.
    vertices = [[extra, y, z] for y in (-10, -8, 10) for z in (-10, 10)]
    return TriangleMesh(vertices, [[0, 2, 1], [1, 2, 3], [2, 4, 3], [3, 4, 5]])


def phantom():
    # Edge at y=20 mm, thick slices along z. The base x normal must rotate onto y.
    data = np.zeros((80, 80, 8), np.float32)
    data[:, 40, :] = 50
    data[:, 41:, :] = 100
    image = Volume(data, np.diag([0.5, 0.5, 4.0, 1.0]))
    matrix = np.array([[0, -1, 0, 18], [1, 0, 0, 20], [0, 0, 1, 14], [0, 0, 0, 1]])
    return image, matrix


def test_samples_are_uniform_by_area():
    points, normals = _sample(plane(), seed=321)
    assert np.mean(points[:, 1] < -8) == pytest.approx(0.1, abs=0.001)
    assert np.allclose(normals, [1, 0, 0])


def test_registered_sheet_scores_better_than_shifted_copy():
    meshes = {"vertebrae_A": plane(), "vertebrae_B": plane(1.5)}
    result = evaluate(meshes, *phantom())
    assert result == evaluate(dict(reversed(meshes.items())), *phantom())
    aligned, shifted = result.values()
    assert aligned["on_edge"] > 0.95
    assert aligned["displaced"] < 0.05
    assert aligned["offset_mm"] <= 0.25
    assert shifted["on_edge"] < 0.05
    assert shifted["offset_mm"] == pytest.approx(1.5, abs=0.25)


def test_inconclusive_results_and_no_invalid_json():
    image, matrix = phantom()
    empty = TriangleMesh(np.zeros((3, 3)), [[0, 1, 2]])
    pieces = {"spinal_canal": empty, "sacrum": plane(1000)}
    assert evaluate(pieces, image, matrix) == dict.fromkeys(pieces)
    flat = image.with_data(np.zeros_like(image.data))
    rows = evaluate({"vertebrae_A": plane()}, flat, matrix)
    assert rows == {"vertebrae_A": None}
    json.dumps([rows, summarize(rows)], allow_nan=False)


def test_group_means_use_equal_weight_and_report_missing_pieces():
    good = {"points": 4000, "on_edge": 1.0, "displaced": 0.0, "offset_mm": 0.0}
    bad = {"points": 200, "on_edge": 0.0, "displaced": 0.5, "offset_mm": 1.5}
    summary = summarize(
        {
            "vertebrae_A": good,
            "vertebrae_B": bad,
            "vertebrae_C": None,
            "intervertebral_disc_A_B": good,
            "spinal_canal": None,
        }
    )
    assert summary["vertebrae"]["on_edge"] == 0.5
    assert summary["vertebrae"]["coverage"] == pytest.approx(2 / 3)
    assert summary["all"]["on_edge"] == pytest.approx(2 / 3)
    assert summary["all"]["coverage"] == pytest.approx(3 / 5)
    assert summary["discs"]["evaluated"] == 1
    assert summary["spinal"]["coverage"] == 0
    assert summary["sacrum"]["coverage"] is None


def test_reflection_is_not_a_rigid_registration():
    image, _ = phantom()
    with pytest.raises(ValueError, match="reflection"):
        evaluate({"vertebrae_A": plane()}, image, np.diag([-1, 1, 1, 1]))
