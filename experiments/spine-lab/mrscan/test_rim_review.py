"""The outer surface and simulated weights must survive arbitrarily dark input."""

import base64
import sys
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from trasluz.mesh.surface import TriangleMesh
from trasluz.simulate.section import Plane

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rim_review import cuts, encode, layers


def test_unlit_rim_is_not_an_empty_pixel():
    w = np.array([[0, 65535, 65535], [0, 0, 32768]], dtype="u2")
    c = np.array([[0, 0, 65535], [0, 0, 16384]], dtype="u2")
    values = layers(w, c)
    assert tuple(values[0, 0]) == (0, 0, 0)
    assert tuple(values[0, 1]) == (255, 0, 255)
    assert tuple(values[0, 2]) == (255, 255, 0)
    with Image.open(BytesIO(base64.b64decode(encode(values)))) as frame:
        assert frame.size == (2, 3)
        np.testing.assert_array_equal(np.array(frame)[1, 0], values[0, 1])
    with pytest.raises(ValueError):
        layers(c, w)


def test_geometry_is_independent_of_grey_and_depth_uses_thickness():
    tetra = TriangleMesh(
        [[2, 3, -1], [6, 3, -1], [2, 7, -1], [2, 3, 3]],
        [[0, 2, 1], [0, 1, 3], [1, 2, 3], [0, 3, 2]],
    )
    grid = np.diag([1.0, 1.0, 6.0, 1.0])
    planes = [Plane(np.full((12, 14), v), grid, 2.0) for v in (0, 255)]
    rows = cuts(tetra, planes[0])
    assert rows == cuts(tetra, planes[1])
    for row, upper in zip(rows, [5.5, 5.0, 4.5], strict=True):
        (loop,) = row
        assert loop[0] == loop[-1]
        np.testing.assert_allclose(np.amax(loop, axis=0), [upper, upper + 1])
