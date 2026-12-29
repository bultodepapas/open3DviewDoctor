"""Check V19's observation contract on older synthetic shapes only."""

import sys
from pathlib import Path

import numpy as np
import pytest
from scipy import ndimage as ndi

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v17"))
import protocol17
from protocol17 import HIDDEN, PLANES, SIZE, phantom
from stress19 import SCENARIOS, SEEDS, challenge

DEV = (17, 101, 202, 303, 404, 505, 606)


def test_design():
    assert SEEDS == tuple(range(1904, 1920))
    assert set(DEV).isdisjoint(SEEDS)
    assert len(set(SCENARIOS)) == 9
    with pytest.raises(ValueError):
        challenge(17, "unknown")


def _same(a, b):
    assert a.dtype == b.dtype and a.shape == b.shape and a.tobytes() == b.tobytes()


@pytest.mark.parametrize("seed", DEV)
def test_internal_edges_and_paired_worlds(seed):
    clean, original, _ = challenge(seed, "clean")
    single, isolated, region = challenge(seed, "single")
    error, observed, box = challenge(seed, "patch")
    real, signal, box_real = challenge(seed, "real")
    weak_error, flat, box_flat = challenge(seed, "weak_false")
    weak_real, flat_real, box_flat_real = challenge(seed, "weak_real")

    for other in (box, box_real, box_flat, box_flat_real):
        _same(region, other)
    assert region.dtype == bool and region.shape == SIZE
    assert region.sum() == 4 * 14 * SIZE[2]
    assert not region[PLANES].any()
    for case in (single, error, real, weak_error, weak_real):
        _same(case.primary, clean.primary)
        _same(case.primary, case.truth[PLANES])
        _same(case.image, clean.image)
        _same(case.baseline, clean.baseline)
        _same(case.cross[PLANES], clean.cross[PLANES])
    for case in (single, error, weak_error):
        _same(case.truth, clean.truth)
    for case in (real, weak_error, weak_real):
        _same(case.cross, error.cross)
    _same(real.cross, real.truth[:, PLANES])
    _same(real.truth, weak_real.truth)
    _same(flat, flat_real)
    _same(original, isolated)
    _same(original, observed)
    assert not np.array_equal(observed, signal)
    assert not np.array_equal(flat, signal)

    # Check every affected column, including the unsampled rows between the anchors.
    diff = real.truth != error.truth
    assert diff[HIDDEN].sum() == 4 * 4 * 2
    assert diff.sum() == 4 * 6 * 2 and region[diff].all()
    x, y = np.nonzero(diff.any(axis=2))
    assert np.ptp(x) == 3 and np.ptp(y) == 5
    assert (diff.sum(axis=2)[x, y] == 2).all()
    lower = 1 + (seed // 2) % 2
    assert (real.truth[diff] == lower + 1 - seed % 2).all()
    assert (error.truth[diff] == lower + seed % 2).all()
    changed = single.cross != clean.cross
    assert changed.sum() == 2 and changed.any(axis=2).sum() == 1
    _same(single.cross[changed], real.cross[changed])


@pytest.mark.parametrize("name", ["clean", "shift", "warp", "absent"])
def test_controls(name):
    case, signal, box = challenge(17, name)
    expected = phantom(
        17, missing=name == "absent", shift=int(name == "shift"), warp=name == "warp"
    )
    for field in ("primary", "image", "baseline", "truth"):
        _same(getattr(case, field), getattr(expected, field))
    if name == "absent":
        assert case.cross is signal is box is None
        return
    _same(case.cross, expected.cross)
    assert signal.dtype == np.float32 and signal.shape == case.cross.shape
    _, clean, _ = challenge(17, "clean")
    if name == "warp":
        clean[23:27, 4:7, 3:] = clean[23:27, 4:7, :-3].copy()
        clean[23:27, 4:7, :3] = 20
        expected_box = np.zeros(SIZE, dtype=bool)
        expected_box[23:27, 20:35] = True
        _same(box, expected_box)
    else:
        assert box is None
        if name == "shift":
            clean[1:] = clean[:-1].copy()
            clean[0] = 20
    _same(signal, clean)


@pytest.mark.parametrize("name", ["patch", "real", "weak_false", "weak_real"])
def test_hidden_changes_do_not_leak(monkeypatch, name):
    case, signal, box = challenge(17, name)
    alternate = protocol17.blocks(17)
    alternate[HIDDEN] = 0
    monkeypatch.setattr(protocol17, "blocks", lambda seed: alternate)
    replay, image, region = challenge(17, name)
    assert np.any(case.truth != replay.truth)
    for field in ("primary", "image", "baseline", "cross"):
        _same(getattr(case, field), getattr(replay, field))
    _same(signal, image)
    _same(box, region)


def test_acquisition_uses_each_observed_plane_and_shared_noise():
    noise = []
    for name in ("patch", "real", "weak_false", "weak_real"):
        case, image, _ = challenge(17, name)
        means = [20, 120, 120, 120] if name.startswith("weak") else [20, 120, 65, 145]
        expected = np.stack(
            [
                ndi.gaussian_filter(np.asarray(means, np.float32)[plane], 0.6)
                for plane in case.truth[:, PLANES].swapaxes(0, 1)
            ],
            axis=1,
        )
        noise.append(image - expected)
        np.testing.assert_allclose(noise[-1], noise[0], atol=2e-5)
