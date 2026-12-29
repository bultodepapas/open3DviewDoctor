"""End-to-end synthetic checks on the transition and noise rules."""

import csv
import shutil
from pathlib import Path

import numpy as np
import pytest
from branches import Peaks, S, assign, candidates, profiles, read
from compare_branches import choose, verify
from elastic import Evidence, Slab
from mixed_noise import adaptive, mixed
from scipy.sparse import diags
from scipy.special import ndtr
from stress_gray import texture
from validate_mixed import verify as verify_noise

from trasluz.core.volume import Volume

HERE = Path(__file__).resolve().parent


def fit(rows):
    traces = np.repeat(np.asarray(rows)[:, None], 3, axis=1)
    return profiles(traces, np.full(len(rows), 0.6), 0.04)


def test_signed_contrast_and_exact_drift_projection():
    one = ndtr((S - 0.4) / 0.6)
    two = ndtr((S - 0.2) / 0.6) - 1.6 * ndtr((S - 2.2) / 0.6)
    result = fit([one, two, 2 - two + 0.12 * S, two[::-1], np.ones_like(S), S])
    np.testing.assert_array_equal(result.pair, [False, True, True, True, False, False])
    np.testing.assert_allclose(result.left[:4], [0.4, 0.2, 0.2, -2.2], atol=0.02)
    np.testing.assert_allclose(result.right[:4], [0.4, 2.2, 2.2, -0.2], atol=0.02)
    assert not result.weight[4:].any()
    np.testing.assert_allclose(result.weight[1:4], result.weight[1])


def test_local_symmetric_ambiguity_abstains():
    two = ndtr((S + 1) / 0.6) - 1.6 * ndtr((S - 1) / 0.6)
    peaks = fit([two])
    assert peaks.pair[0] and peaks.weight[0] > 0
    assert not assign(peaks).weight.any()


def test_branch_linkage_is_equivariant_to_reflection():
    edges = diags([1.0, 1.0], [-1, 1], shape=(10, 10), format="csr")
    left = np.array([-0.1] * 6 + [-0.4, -0.8, -1.2, -1.55])
    right = left + 2
    flags = np.ones(10, dtype=bool)
    positive = Peaks(left, right, np.ones(10), flags, flags)
    negative = Peaks(-right, -left, np.ones(10), flags, flags)
    assert assign(positive).shift[-1] > 0
    np.testing.assert_allclose(assign(positive, edges).shift, left)
    np.testing.assert_allclose(assign(negative, edges).shift, -left)
    # A gap in either fitted branch prevents borrowing identity across it.
    right[-1] = 0.05
    assert assign(positive, edges).shift[-1] > 0


def test_geometry_stays_inside_one_native_slice_and_obeys_locks():
    x = np.indices((45, 33, 8))[0]
    data = ndtr(((x - 22) * 0.5 - 0.4) / 0.6)
    vol = Volume(data, np.diag([0.5, 0.5, 2.0, 1.0]))
    view = Slab(vol, 1.6, 1.0, 0.04)
    points = vol.index_to_patient([[22, 12, 3], [22, 12, 3], [22, 12, 3.49], [2, 12, 3]])
    normals = np.tile([1.0, 0.0, 0.0], (4, 1))
    locked = np.array([False, True, False, False])
    p = read(view, points, normals, locked)
    np.testing.assert_array_equal(p.sampled, [True, False, False, False])
    vol.data[:, :, 4] = 1e4
    copy = read(view, points, normals, locked)
    np.testing.assert_array_equal(copy.weight, p.weight)
    assert not np.any(copy.weight[1:])


def test_previous_edit_requires_two_long_pair_votes_and_discrepancy():
    active = Evidence(np.array([1.0, 0.2, 1.0, 0.2]), np.ones(4))
    dual = np.array([[1, 1, 1, 0], [1, 1, 0, 0]], dtype=bool)
    old = np.array([True, True, True, False])
    allowed = candidates("revisit", [active, active], dual, old, np.zeros(4))
    np.testing.assert_array_equal(allowed, [True, False, False, True])


def test_mixed_difference_cancels_additive_brightness():
    rng = np.random.default_rng(80)
    noise = rng.normal(0, 3, (50, 54, 11))
    x, y, z = np.indices(noise.shape)
    drift = 20 * x + 50 * np.sin(y / 5) - 7 * z
    assert mixed(noise + drift) == pytest.approx(mixed(noise))
    assert mixed(noise) == pytest.approx(3, abs=0.15)
    with pytest.raises(ValueError):
        mixed(noise, 0)


def test_uniform_smooth_texture_still_uses_inflation():
    v = Slab.prepare(Volume(texture(27, 0)[:44, :50, :9], np.diag([0.5, 0.5, 3, 1])), 3)
    assert adaptive(v).noise > v.noise * 2


def test_no_validation_switch_or_silent_result_change(tmp_path):
    assert verify(HERE / "branch-results") == "revisit"
    with (HERE / "branch-results/validation.csv").open() as f, pytest.raises(ValueError):
        choose(list(csv.DictReader(f)))
    for k in ("validation.csv", "validation.json"):
        shutil.copyfile(HERE / "mixed-results" / k, tmp_path / k)
    assert verify_noise(tmp_path) == "mixed"
    with (tmp_path / "validation.csv").open("a") as f:
        f.write("\n")
    with pytest.raises(ValueError):
        verify_noise(tmp_path)
