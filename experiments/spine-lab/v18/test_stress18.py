"""Development checks for the synthetic observations. No evaluation shapes are generated."""

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v17"))
import protocol17
import stress18
from protocol17 import HIDDEN, PLANES, SIZE, fill, phantom
from stress18 import SCENARIOS, SEEDS, challenge

DEV = 17


def test_frozen_design_is_separate_from_v17():
    assert len(set(SEEDS)) == len(SEEDS) == 8
    assert set(SEEDS).isdisjoint({DEV, 101, 202, 303, 404, 505, 606})
    assert len(SCENARIOS) == 8
    with pytest.raises(ValueError):
        challenge(DEV, "unknown")


@pytest.mark.parametrize(
    ("name", "settings"),
    [
        ("clean", {}),
        ("damage", {"damaged": True}),
        ("weak", {"damaged": True, "weak": True}),
        ("absent", {"damaged": True, "missing": True}),
        ("shift", {"damaged": True, "shift": 1}),
        ("local_warp", {"warp": True}),
    ],
)
def test_v17_controls(name, settings):
    actual, region = challenge(DEV, name)
    expected = phantom(DEV, **settings)
    for key in ("truth", "primary", "image", "cross", "baseline"):
        np.testing.assert_array_equal(getattr(actual, key), getattr(expected, key))
    if name == "local_warp":
        tile = np.zeros(SIZE, dtype=bool)
        tile[23:27, 20:35, :] = True
        np.testing.assert_array_equal(region, tile)
    else:
        assert region is None


def test_smooth_corruption_is_paired_invisible_at_intersections_and_covered():
    clean, _ = challenge(DEV, "clean")
    damage, _ = challenge(DEV, "damage")
    smooth, region = challenge(DEV, "smooth_warp")
    mixed, mixed_region = challenge(DEV, "mixed")
    for before, after in ((clean, smooth), (damage, mixed)):
        for key in ("truth", "primary", "image", "baseline"):
            np.testing.assert_array_equal(getattr(before, key), getattr(after, key))
        np.testing.assert_array_equal(before.cross[PLANES], after.cross[PLANES])
    np.testing.assert_array_equal(smooth.cross, mixed.cross)
    np.testing.assert_array_equal(region, mixed_region)
    assert region.dtype == bool and region.shape == SIZE
    assert region[PLANES].any() and region[:, PLANES].any() and not region.all()
    changed = smooth.cross != clean.cross
    assert changed.any() and region[:, PLANES][changed].all()
    # The secondary interpolator can propagate a change beyond the shifted lines.
    original = fill(clean.cross.swapaxes(0, 1).copy()).swapaxes(0, 1)
    shifted = fill(smooth.cross.swapaxes(0, 1).copy()).swapaxes(0, 1)
    assert (original[HIDDEN] != shifted[HIDDEN]).any()
    np.testing.assert_array_equal(original[~region], shifted[~region])


def test_hidden_values_cannot_affect_observations_or_region(monkeypatch):
    control, region = challenge(DEV, "mixed")
    altered = control.truth.copy()
    altered[HIDDEN] = 0
    monkeypatch.setattr(protocol17, "blocks", lambda seed: altered)
    replay, replay_region = challenge(DEV, "mixed")
    assert (control.truth != replay.truth).any()
    for key in ("primary", "image", "cross", "baseline"):
        np.testing.assert_array_equal(getattr(control, key), getattr(replay, key))
    np.testing.assert_array_equal(region, replay_region)


def test_tapered_shift_pads_with_background_and_region_ignores_label_content(monkeypatch):
    case, region = challenge(DEV, "smooth_warp")
    # Mark both ends of every sampled column. Seed 17 moves towards increasing Z.
    markers = np.zeros_like(case.cross)
    markers[:, :, 0] = 1
    markers[:, :, -1] = 2
    monkeypatch.setattr(stress18, "phantom", lambda seed, **opts: replace(case, cross=markers))
    replay, replay_region = challenge(DEV, "smooth_warp")
    np.testing.assert_array_equal(region, replay_region)
    assert (np.count_nonzero(replay.cross == 1, axis=2) == 1).all()
    offset = (replay.cross == 1).argmax(axis=2)
    assert set(np.unique(offset)) == {0, 1, 2}
    assert (replay.cross[:, :, 0][offset > 0] == 0).all()
    assert not (replay.cross[offset > 0] == 2).any()
