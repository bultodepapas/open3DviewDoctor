"""Development-only checks for sequential V21V decisions."""

import json
from dataclasses import replace

import numpy as np
import pytest
from protocol21 import GROUPS, SCENARIOS, development
from scipy import ndimage as ndi
from v import steps


@pytest.mark.parametrize("seed", (17, 101, 202))
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_individual_locks(seed, scenario):
    obs = development(seed, scenario)
    built = np.zeros_like(obs.known)
    discs, caps = GROUPS[1:3]
    order = {}
    for key, mask, notes in steps(obs):
        assert key in obs.keys and key not in order
        assert mask.dtype == bool and not mask.flags.writeable
        assert not built[mask].any()
        assert ndi.label(mask)[1] == 1
        built[mask] = key
        json.dumps(notes, allow_nan=False)
        assert sum(s["accepted"] for s in notes["sections"]) == mask.sum()
        assert sum(s["fixed"] for s in notes["sections"]) == (obs.known == key).sum()
        if key in discs:
            i = discs.index(key)
            assert notes["disc"] == i + 1
            for face, cap in zip(("low", "high"), caps[2 * i : 2 * i + 2], strict=True):
                interface = notes["interfaces"][face]
                if cap in obs.keys:
                    assert interface["cap"] == cap
                else:
                    assert interface is None
        order[key] = notes["support_score"]
    assert set(order) == set(obs.keys)
    assert [k for k in order if k in discs] == [k for k in discs if k in obs.keys]
    remaining = list(order)
    while remaining:
        disc = next((k for k in remaining if k in discs), None)
        eligible = [k for k in remaining if k not in discs or k == disc]
        assert order[remaining.pop(0)] == max(order[k] for k in eligible)
    np.testing.assert_array_equal(built[obs.fixed], obs.known[obs.fixed])


def test_flat_image_abstains_from_contrast():
    obs = development(17)
    flat = np.zeros_like(obs.image)
    flat.flags.writeable = False
    for key, mask, notes in steps(replace(obs, image=flat)):
        assert notes["contrast_cells"] == 0
        np.testing.assert_array_equal(mask[obs.fixed], obs.known[obs.fixed] == key)
