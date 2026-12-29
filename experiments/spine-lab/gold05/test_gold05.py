"""Synthetic local reconstruction tests. No scans or Blender required."""

import sys
from pathlib import Path

import numpy as np
import pytest

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh
from trasluz.simulate.shapes import ball, box

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local05 import extract, lattice, locate, support

# isort: split
from assemble05 import outside
from check05 import choose, contrast, coverage
from release05 import validate_scope


def test_registered_seed_requires_real_card_coordinates():
    m = np.eye(4)
    m[:3, 3] = [7, 8, 9]
    row = {"accepted": True, "series": "cross", "matrix": m, "size": [7, 6]}
    assert np.allclose(locate(row, [2, 3]), [9, 11, 9])
    for point in ([-0.1, 0], [7, 0], [0, 6], [0, np.nan]):
        with pytest.raises(ValueError):
            locate(row, point)
    with pytest.raises(ValueError):
        locate({**row, "accepted": False}, [2, 3])


def test_companion_transform_and_single_component():
    data = np.zeros((35, 30, 25))
    data[17:22, 13:18, 7:12] = 1
    data[8:11, 13:18, 6:12] = 1
    pose = np.eye(4)
    pose[0, 3] = 4.0
    centre = np.array([15.0, 15.0, 9.0])
    field, origin = lattice(Volume(data, np.eye(4)), pose, centre, [14, 8, 6])
    mesh = extract(field, origin, 0.4, 0.5, centre)
    assert np.allclose(mesh.points.mean(0), centre, atol=0.05)
    assert mesh.points[:, 0].min() > 12
    with pytest.raises(ValueError, match="Unsupported"):
        extract(field, origin, 0.4, 0.5, centre + [5, 0, 0])
    with pytest.raises(ValueError, match="border"):
        extract(np.ones((5, 5, 5)), np.zeros(3), 1.0, 0.5, np.ones(3))


def test_local_signal_weight_cannot_invent_support():
    field = np.zeros((16, 16, 10))
    field[3:14, 3:14, 2:9] = 0.85
    im = np.ones_like(field)
    im[5:10, 5:10] = 0.0
    weighted = support(field, np.zeros(3), Volume(im, np.diag([0.4, 0.4, 0.4, 1])))
    assert np.all((weighted >= 0) & (weighted <= field))
    assert weighted[7, 7, 6] > weighted[4, 4, 6]
    with pytest.raises(ValueError, match="contrast"):
        support(field, np.zeros(3), Volume(im * 0, np.eye(4)))


def test_native_sampling_uses_three_slab_depths():
    im = Volume(np.zeros((20, 20, 10)), np.diag([1.0, 1.0, 3.0, 1.0]))
    solid = box([9.0, 8.0, 12.0], (6.0, 6.0, 1.6))
    fraction = coverage(solid, im, 3.0)
    assert fraction[9, 8, 4] == pytest.approx(1 / 3)
    assert fraction[9, 8, 3] == 0
    assert coverage(solid, im, 1.0)[9, 8, 4] == 1


def test_contrast_and_rejection():
    a = np.zeros((32, 32))
    b = a.copy()
    b[12:20, 12:20] = 1.0
    assert contrast(1 - b, a, a, (1, 1), 1) is None
    assert contrast(1 - b, a, b, (1, 1), 1)["contrast"] == 1.0
    assert contrast(b, a, b, (1, 1), 1)["contrast"] == -1.0
    good = [{"slice": 1, "contrast": 0.2}, {"slice": 2, "contrast": 0.12}]
    valid = {k: good for k in ("cross", "source", "t1")}
    assert choose({"a": valid}) == "a"
    assert choose({}) is None
    assert choose({"missing": {"t1": good}}) is None
    for k in valid:
        for bad in (
            [],
            good[:1],
            good + [{"slice": i, "contrast": -0.3} for i in (3, 4, 5)],
            good * 2,
            [*good, {"slice": 3, "contrast": np.nan}],
        ):
            assert choose({"a": {**valid, k: bad}}) is None


def test_revision_guards_unrelated_structures_and_remote_faces():
    m = ball([0, 0, 0], 5, n=8)
    anchor = m.points[-1]
    radii = np.full(3, 2.0)
    assert np.array_equal(
        outside(m, anchor, radii),
        outside(TriangleMesh(m.points, np.roll(m.triangles[::-1], 1, axis=1)), anchor, radii),
    )
    v = m.points.copy()
    v[-1, 2] += 0.1
    local = TriangleMesh(v, m.triangles)
    prior = {"sacrum": m, "other": m}
    current = {**prior, "sacrum": local}
    validate_scope(prior, current, local, anchor, radii)
    with pytest.raises(ValueError):
        validate_scope(prior, {**current, "other": local}, local, anchor, radii)
    remote = v.copy()
    remote[0, 2] += 0.05
    invalid = TriangleMesh(remote, m.triangles)
    with pytest.raises(ValueError):
        validate_scope(prior, {**current, "sacrum": invalid}, invalid, anchor, radii)
