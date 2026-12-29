"""Synthetic checks for the offline slice comparison."""

import base64
import json
import re

import numpy as np
import pytest
from weave_view import render


def fixture():
    x, y, z = np.mgrid[:5, :3, :7]
    a = (x + 5 * y + 15 * z - 10) / 80
    return a[:, :, ::3], a, a[::-1], (x + z) % 3 == 1, (1, 0.4, 0.8), 3


def test_canvas_payload_round_trip_and_grid():
    arrays = fixture()
    page = render(*arrays)
    assert "@@" not in page
    assert "default-src 'none'" in page and "https:" not in page
    grid = json.loads(re.search(r"const grid = (.+);", page)[1])
    assert grid == {"shape": [5, 3, 7], "spacing": [1, 0.4, 0.8], "factor": 3}
    for key, a in zip(("RAW", "LINEAR", "FUSED", "MASK"), arrays):
        encoded = re.search(f'<script type="application/octet-stream" id="{key}">([^<]+)', page)[1]
        data = np.frombuffer(base64.b64decode(encoded, validate=True), np.uint8)
        if key == "MASK":
            assert data.size == (a.size + 7) // 8
            actual = np.unpackbits(data, bitorder="little", count=a.size)
            np.testing.assert_array_equal(actual.reshape(a.shape, order="F"), a)
        else:
            actual = data.reshape(a.shape, order="F") / 255
            np.testing.assert_allclose(actual, a.clip(0, 1), atol=0.50001 / 255)


@pytest.mark.parametrize(
    ("index", "bad"),
    [
        (0, np.empty((5, 3, 0))),
        (1, np.empty((5, 3, 8))),
        (2, np.full((5, 3, 7), np.nan)),
        (3, np.ones((5, 3, 7))),
        (4, [1, 2, 0]),
        (4, [1, np.inf, 2]),
        (5, 0),
        (5, 3.5),
    ],
)
def test_refuse_ambiguous_grid_or_data(index, bad):
    args = list(fixture())
    args[index] = bad
    with pytest.raises(ValueError):
        render(*args)
