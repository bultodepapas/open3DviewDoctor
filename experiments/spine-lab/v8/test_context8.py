"""Self-contained routing, evidence and spatial tests using invented records and phantoms."""

import re
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from context8 import GUIDES, ROLES, cards, compose
from guide8 import build
from link8 import program, template
from native8 import Volume, central_mask, describe, frame_rows, project
from reading8 import reading
from trace8 import score

from trasluz.simulate.shapes import ball


def test_guide_and_composer(tmp_path):
    catalog = cards()
    assert len(catalog) == len(GUIDES) * 10
    assert all("](https://" in s for title, s in catalog.values())
    for role in ROLES:
        text = compose(role, ["M02", "B08"])
        assert all(k + " · " in text for k in ["M02", "B08", "S01", "S05", "S06", "S07", "S10"])
        assert "M03 · " not in text and "https://" not in text
    with pytest.raises(ValueError):
        compose("reader", ["../../secret"])
    dest = tmp_path / "guide.html"
    build(dest)
    page = dest.read_text()
    assert page.count("<article ") == len(catalog)
    assert "](https://" not in page
    assert not re.search(r"<(script|img|link)[^>]+(?:src|href)=", page)
    assert "data-pair" in template() and "im.regions" in program()


@pytest.mark.parametrize(
    "name,expected",
    [
        ("vertebrae_L3", "B03"),
        ("intervertebral_disc_L2_L3", "B08"),
        ("ax9_5121", "M04"),
        ("inferior_vena_cava", "N08"),
        ("spinal_cord", "N02"),
    ],
)
def test_anchors(name, expected):
    keys, _ = reading(name)
    assert expected in keys.split()
    assert set(keys.split()) <= cards().keys()


def test_pair_requires_both():
    assert score({"a": {"id": "S02", "action": "B"}}, {"a": {"id": "S02", "action": "A"}})[
        "score"
    ] == {"id": 1, "action": 0, "pair": 0}


def test_rank_stable_and_suppressed():
    mask = np.ones((9, 9, 3), bool)
    raw = np.arange(81).reshape(9, 9)

    def measure(a):
        return describe(mask, [1, 1], a, np.sort(a, axis=None))

    assert measure(raw)["rank"] == measure(3 * raw + 5)["rank"]
    assert measure(raw)["n"] == 49
    assert measure(raw)["rank"][1] == 50
    assert "rank" not in measure(raw * 0)
    mask[:, :, 0] = False
    assert measure(raw) == {"center": 81, "n": 0}


def test_cropped_mask_and_reprojection():
    grid = Volume(np.arange(25 * 32 * 5).reshape(25, 32, 5), np.diag([1, 1, 3, 1]))
    obj = ball([10, 12, 6], 5.1, n=18)
    (x, y), mask = central_mask(obj, grid, 3)
    assert mask[10 - x.start, 12 - y.start, 2].all()
    assert not mask[10 - x.start, 12 - y.start, 0, 1]
    with pytest.raises(ValueError):
        central_mask(obj, grid, 1)
    settings = {
        "shape": list(grid.shape),
        "spacing": grid.spacing,
        "tr_ms": 10,
        "te_ms": 1,
        "inversion_ms": [],
        "accepted": True,
        "thickness_mm": 3,
    }
    rows = frame_rows("mock", grid, np.eye(4), settings, {"sphere": obj})
    assert rows[2]["regions"]["sphere"]["n"] > 12
    assert rows[2]["matrix"][2][-1] == 6
    paths, errors = project({"sphere": obj}, rows, True)
    assert len(errors) == 3 and not paths[0] and paths[2]
    settings["accepted"] = False
    with pytest.raises(ValueError):
        frame_rows("mock", grid, np.eye(4), settings, {})
