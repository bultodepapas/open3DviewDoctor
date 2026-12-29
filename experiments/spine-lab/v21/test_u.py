"""V21U. Synthetic section, ordering and occupancy checks."""

import json
from dataclasses import replace

import numpy as np
import pytest
from protocol21 import GROUPS, SCENARIOS, SIZE, development
from scipy import ndimage as ndi
from u import steps


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("seed", (17, 101, 202))
def test_independent_locks(seed, scenario):
    obs = development(seed, scenario)
    result = np.zeros(SIZE, np.uint8)
    sequence = []
    for key, mask, notes in steps(obs):
        json.dumps(notes, allow_nan=False)
        assert mask.shape == SIZE and mask.dtype == bool
        assert not result[mask].any()
        result[mask] = key
        sequence.append(key)
        components, count = ndi.label(mask)
        assert count == notes["components"]
        assert np.array_equal(np.unique(components[obs.known == key]), np.arange(1, count + 1))
        if key in GROUPS[3] + GROUPS[4]:
            assert notes["spans"] and count == 1
    assert sequence == [
        k for group in (3, 4, 2, 1, 0, 5, 6) for k in GROUPS[group] if k in obs.keys
    ]
    np.testing.assert_array_equal(result[obs.fixed], obs.known[obs.fixed])


@pytest.mark.parametrize("split", (True, False))
def test_no_trace_across_ambiguous_or_missing_section(split):
    obs = development(17, "absent")
    known = obs.known.copy()
    plane = known[:, :, 32]
    if split:
        plane[0, 0] = 14
    else:
        plane[plane == 14] = 0
    key, mask, notes = next(steps(replace(obs, known=known)))
    assert key == 14
    assert not mask[:, :, 28:32].any()
    assert not mask[:, :, 33:37].any()
    assert any(span["decision"] == "missing or split" for span in notes["spans"])


def test_single_plane_sheet_preserves_disjoint_evidence():
    obs = development(202, "absent")
    mask = next(mask for key, mask, _ in steps(obs) if key == 11)
    np.testing.assert_array_equal(mask, obs.known == 11)
    assert ndi.label(mask)[1] == 2
