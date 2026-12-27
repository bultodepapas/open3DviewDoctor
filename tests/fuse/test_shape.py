"""The functions for one structure: masks in, LPS millimetres out, against the phantom's formula."""

import numpy as np
import pytest
from series_phantom import BODY, CENTRE, coarse, image, labels

from trasluz.fuse.shape import Companion, agreement_of, outline_of, refine_mask, surface_of

MODEL = 1.5


@pytest.fixture(scope="module")
def refined():
    return refine_mask(image("sag", noise=4, seed=1, bumps=()), coarse(labels("sag", bumps=())), MODEL)


def off(points) -> np.ndarray:
    """Distance to the ellipsoid, to first order, in mm."""
    p = points - CENTRE
    f = np.sqrt(((p / BODY) ** 2).sum(1))
    return np.abs(f - 1) * f / np.linalg.norm(p / BODY**2, axis=1)


def test_outline_and_surface_lie_on_the_solid_in_patient_millimetres(refined):
    points, normals = outline_of(refined)
    assert points.shape == normals.shape and points.shape[1] == 3
    assert np.median(off(points)) < 0.3
    first = image("sag", noise=4, seed=1, bumps=())
    shape = surface_of(first, refined, [Companion("ax", image("ax", noise=4, seed=2, bumps=()), coarse(labels("ax", bumps=())))])
    assert shape.record.series[0].used
    assert np.median(off(shape.mesh.points)) < 0.4
    got = agreement_of(first, shape.mesh)
    assert got.on_edge > got.displaced + 0.5


def test_the_caller_limits_the_reach(refined):
    first, mask = image("sag", bumps=()), coarse(labels("sag", bumps=()))
    short = refine_mask(first, mask, MODEL, reach_mm=0.3)
    assert short.record.reach_mm == pytest.approx(0.3)
    assert short.record.structures[0].moved_p95_mm < refined.record.structures[0].moved_p95_mm
    with pytest.raises(ValueError, match="two voxels"):
        refine_mask(first, mask, MODEL, reach_mm=9)


def test_a_wrong_edge_model_finds_no_edge():
    first, mask = image("sag", bumps=()), coarse(labels("sag", bumps=()))  # bright inside
    right, wrong = (
        refine_mask(first, mask, MODEL, edge=e).record.structures[0]
        for e in ("darker_outside", "brighter_outside")
    )
    assert right.on_edge_share > 0.9
    assert wrong.on_edge_share < 0.1
    with pytest.raises(ValueError, match="edge model"):
        refine_mask(first, mask, MODEL, edge="soft")
