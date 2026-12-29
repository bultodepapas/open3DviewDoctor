"""Independent finite-grid observer and exact paired simulation checks."""

import json

import numpy as np
import pytest
import twin_oracle
import twin_report
from margin_reader import box_step


def test_known_affine_and_step_optimum_agrees_with_dense_least_squares():
    s, t = (v.ravel() for v in np.mgrid[-5.0:5.0:0.4, -1.0:1.0:0.5])
    signal = 0.9 + 0.4 * s - 0.5 * t - 3 * box_step(s - 0.09, 0.48, 0.3)
    position = np.array([-0.33, 0.09, 0.63])
    widths = np.array([0.4, 0.48, 0.9])
    direct = []
    for p in position:
        residuals = []
        for width in widths:
            design = np.column_stack((np.ones_like(s), s, t, box_step(s - p, width, 0.3)))
            residuals.append(np.linalg.lstsq(design, signal, rcond=None)[1][0])
        direct.append(min(residuals))
    actual = twin_oracle.mismatch(s, t, signal, 0.3, position, widths)
    np.testing.assert_allclose(actual, direct, atol=1e-10)
    assert actual.argmin() == 1


def test_reproduce_tilted_layer_distance_and_link_to_stress_table():
    result = json.loads((twin_report.FOLDER / "oracle.json").read_bytes())
    computed = twin_oracle.run(result["method"])
    assert result["method"] == computed["method"]
    for before, after in zip(result["sites"], computed["sites"], strict=True):
        assert before == pytest.approx(after, abs=1.0e-10)
    summary = twin_report.payload()["detectability"]
    assert sum(row["count"] for row in summary) == len(result["sites"])
