"""The JavaScript bridge and trasluz.core.coords give the same numbers for the same points."""

from __future__ import annotations

import numpy as np
import pytest

from trasluz.core.coords import LPS_RAS, gltf_m_to_lps_mm, is_mirror, lps_mm_to_gltf_m
from trasluz.phantoms.grids import make_grid, rotation_xyz

POINTS = np.vstack(
    [np.zeros(3), np.eye(3), -np.eye(3), np.random.default_rng(7).uniform(-900, 900, (40, 3))]
)
MODULE = "const b = await import('/js/bridge.js');"


@pytest.fixture
def page(open_page, chiral_url):
    return open_page(chiral_url)


def through(page, function: str, points) -> np.ndarray:
    script = f"async (points) => {{ {MODULE} return points.map((p) => b.{function}(p)); }}"
    return np.array(page.evaluate(script, np.asarray(points).tolist()))


def test_the_same_numbers_as_the_pipeline(page):
    np.testing.assert_allclose(through(page, "lpsToGltf", POINTS), lps_mm_to_gltf_m(POINTS), atol=1e-12)
    np.testing.assert_allclose(through(page, "gltfToLps", POINTS / 1000), gltf_m_to_lps_mm(POINTS / 1000), atol=1e-9)
    ras = POINTS @ LPS_RAS[:3, :3]
    np.testing.assert_allclose(through(page, "lpsToRas", POINTS), ras, atol=1e-12)
    np.testing.assert_allclose(through(page, "rasToLps", ras), POINTS, atol=1e-12)


def test_there_and_back(page):
    np.testing.assert_allclose(through(page, "gltfToLps", through(page, "lpsToGltf", POINTS)), POINTS, atol=1e-9)
    np.testing.assert_allclose(through(page, "rasToLps", through(page, "lpsToRas", POINTS)), POINTS, atol=1e-12)


@pytest.mark.parametrize("name", ["lpsToGltf", "gltfToLps", "lpsToRas", "rasToLps", "lpsDirectionToGltf"])
def test_no_conversion_is_a_mirror(page, name):
    assert not is_mirror(through(page, name, np.eye(3)).T)


def test_letters_name_the_direction(page):
    directions = {
        "L": (1, 0, 0), "R": (-1, 0, 0), "P": (0, 1, 0), "A": (0, -1, 0), "S": (0, 0, 1),
        "I": (0, 0, -1), "RA": (-2, -1, 0), "SL": (1, 0, 2),
    }
    got = page.evaluate(
        f"async (d) => {{ {MODULE} return d.map((v) => b.lettersOf(v)); }}",
        [list(d) for d in directions.values()],
    )
    assert got == list(directions)
    # About six degrees off is still one direction.
    script = f"async () => {{ {MODULE} return b.lettersOf([-10, 1, 0]); }}"
    assert page.evaluate(script) == "R"


def test_the_inverse_of_a_grid(page):
    grid = make_grid((40, 50, 20), (0.7, 0.9, 3.0), direction=rotation_xyz(10, 20, 30), reversed_axes=(1,))
    script = f"async (m) => {{ {MODULE} return b.invertAffine(m); }}"
    np.testing.assert_allclose(page.evaluate(script, grid.tolist()), np.linalg.inv(grid), atol=1e-9)
