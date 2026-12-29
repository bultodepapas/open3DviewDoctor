"""Regression checks for method selection, support classes and cumulative geometry."""

import csv
import json
from pathlib import Path

import elastic
import numpy as np
import pytest
from compare_gray import DEVELOP, TEST, ranking
from continue_gray import check_total, choice, guarded_choice
from gray_fit import combine
from gray_phantom import distance, truncate
from guard_gray import HOLDOUT, SEEDS, conservative, preserve_both
from inputs import FIT
from publish_shell import support_map
from report_shell import direction
from scipy.sparse import csr_matrix
from stress_gray import neighbours

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh

RESULTS = Path(__file__).resolve().parent / "gray-results"


def test_freeze_uses_only_development_and_is_bound_to_code(tmp_path):
    assert set(DEVELOP).isdisjoint(TEST)
    for name in ("choice.json", "development.csv"):
        (tmp_path / name).write_bytes((RESULTS / name).read_bytes())
    result = choice(tmp_path)
    assert result["chosen"] == "A"
    assert result["scores"]["A"]["passed"] and not result["scores"]["AC"]["passed"]
    assert result["scores"]["AC"]["score"] < result["scores"]["A"]["score"]
    result["chosen"] = "AC"
    (tmp_path / "choice.json").write_text(json.dumps(result))
    with pytest.raises(ValueError, match="Unverified"):
        choice(tmp_path)
    with (RESULTS / "test.csv").open() as f:
        rows = list(csv.DictReader(f))
    with pytest.raises(ValueError, match="development"):
        ranking(rows)


def test_follow_up_has_separate_holdout_and_fails_closed(tmp_path):
    assert not (set(SEEDS + DEVELOP + TEST) & set(HOLDOUT))
    for name in ("development.json", "validation.json", "development.csv", "validation.csv"):
        (tmp_path / name).write_bytes((RESULTS / "guard" / name).read_bytes())
    assert set(guarded_choice(tmp_path)) == {"development", "validation"}
    with (tmp_path / "validation.csv").open("a") as file:
        file.write("961,noise,A3,0,0,0,0,0,0,0\n")
    with pytest.raises(ValueError, match="Incomplete"):
        guarded_choice(tmp_path)


def test_three_methods_on_one_view_cannot_create_corroboration():
    vote = elastic.Evidence(np.array([0.21]), np.ones(1))
    mixed = combine([vote, vote, vote])
    assert mixed.weight[0] == 1 and not elastic.agree([mixed]).weight.any()
    far = elastic.Evidence(np.array([1.1]), np.ones(1))
    assert not combine([vote, vote, far]).weight.any()


def test_display_evidence_cannot_override_permissions():
    votes = np.zeros((len(FIT), 2, 5))
    votes[:2, 1] = 1
    votes[1, 1, 1] = 0
    votes[0, 0, 2] = -1
    protected = np.arange(5) == 0
    adjacent = np.arange(5) != 4
    allowed = np.arange(5) == 3
    np.testing.assert_array_equal(support_map(votes, protected, allowed, adjacent), np.arange(5))
    with pytest.raises(ValueError, match="Permission"):
        support_map(votes, protected, allowed)
    votes[0, 0, 0] = np.nan
    with pytest.raises(ValueError, match="evidence"):
        support_map(votes, protected, allowed, adjacent)


def test_guard_requires_joint_local_support():
    one = elastic.Evidence(np.array([0, 0.2, -0.2, 0.8]), np.ones(4))
    graph = csr_matrix(np.ones((4, 4)) - np.eye(4))
    np.testing.assert_array_equal(neighbours(graph, [one, one]), [True, False, False, False])


def test_reject_cumulative_flip_even_when_last_step_passes():
    # Each successive 55° turn is individually admissible.
    def mesh(degrees):
        angle = np.radians(degrees)
        return TriangleMesh(
            np.array([[0.0, 0, 0], [0.3, 0, 0], [0, 0.3 * np.cos(angle), 0.3 * np.sin(angle)]]),
            np.array([[0, 1, 2]]),
        )

    origin, previous, end = (mesh(a) for a in (0, 55, 110))
    step = end.points - previous.points
    np.testing.assert_array_equal(elastic.preserve_faces(previous, step), step)
    with pytest.raises(ValueError, match="total change"):
        check_total(origin, end)
    limited = preserve_both(origin, previous, step)
    assert np.any(limited) and np.linalg.norm(limited) < np.linalg.norm(step)
    for scale in (1, 0.5, 0.25):
        candidate = TriangleMesh(previous.points + scale * limited, previous.triangles)
        assert 0 < check_total(origin, candidate) < elastic.BOUND


@pytest.mark.parametrize("seed", [13, 14])
def test_unsigned_synthetic_interior_and_exterior(seed):
    near, far = distance(seed, np.array([[0.0, 0, 0], [40.0, 0, 0]]))
    assert near < 0 < far


def test_truncation_does_not_leak_between_slices():
    source = np.zeros((30, 32, 4))
    source[15:, :, 2] = 1
    result = truncate(source, 2)
    np.testing.assert_allclose(result.mean((0, 1)), source.mean((0, 1)), atol=1e-14)
    assert result.min() < 0 and result.max() > 1
    assert not np.any(result[:, :, [0, 1, 3]])


def test_noise_estimate_uses_both_axes_and_blocks_pooling_when_correlated():
    i, j, k = np.indices((32, 44, 9))
    data = np.sin(i / 4) + np.cos(j / 4) + k
    frame = np.diag([0.6, 0.7, 2, 1])
    view = elastic.Slab.prepare(Volume(data, frame), 2)
    wide, pool = conservative(view)
    assert not pool and wide.noise > view.noise
    swapped = elastic.Slab.prepare(Volume(data.transpose(1, 0, 2), frame[:, [1, 0, 2, 3]]), 2)
    assert conservative(swapped)[0].noise == pytest.approx(wide.noise)


def test_report_keeps_disagreements_and_missing_scores():
    assert "opuestos" in direction(-0.01, 0.01)
    assert "anterior" in direction(-0.01, -0.01)
    assert "Faltan" in direction(None, 0.2)
