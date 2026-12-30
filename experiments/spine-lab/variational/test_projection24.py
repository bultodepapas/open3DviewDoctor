"""Generated pixels and public synthetic geometry only."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import projection24 as model
import projection_demo
import projection_review as review
import projection_trial as trial
import pytest
from scipy.spatial.transform import Rotation


def test_replay_receipt():
    root = Path(__file__).parent
    report = json.loads((root / "support-results/projection.json").read_bytes())
    for file, digest in report["code_sha256"].items():
        assert hashlib.sha256((root / file).read_bytes()).hexdigest() == digest
    assert report["seeds"] == [min(trial.SEEDS), max(trial.SEEDS)]
    assert set(report["cases"]) == set(trial.CASES)
    for row in report["cases"].values():
        counts = sum(
            row.get(k, 0)
            for k in (
                "ring_rejected",
                "compatible",
                "unresolved",
                "mismatch",
                "widening",
                "uncertain",
                "persistent",
            )
        )
        assert counts == len(trial.SEEDS)
        assert row.get("patterns23", 0) + row.get("added", 0) - row.get("lost", 0) == row.get(
            "compatible", 0
        )
    assert report["cases"]["single"] == report["cases"]["duplicate_shape"]


def test_weight_and_flat_support():
    # The normal-incidence limit has a constant depth integrand.
    pair, d = trial.simulate(141, "single")
    im = replace(pair[0], axes=np.eye(3))
    pts = model.geometry(im, model.frame([0, 0, 1]))[-1]
    long = model.geometry(replace(im, thickness=5.5), model.frame([0, 0, 1]))[-1]
    np.testing.assert_allclose(pts, long, atol=1e-12)
    np.testing.assert_allclose(
        model.integrals(np.zeros((1, 20, 2)), np.zeros(2), 0.8), [[1, 0, 0, 0, 0, 0]]
    )
    flat = replace(pair[0], pixels=np.full_like(pair[0].pixels, 128))
    assert model.evaluate([flat, pair[1]], d)[0] == "unresolved"


def test_validation():
    pair, d = trial.simulate(141, "single")
    for bad in (
        replace(pair[0], axes=np.ones((3, 3))),
        replace(pair[0], thickness=-1),
        replace(pair[0], uv=[1, np.nan]),
    ):
        with pytest.raises(ValueError):
            model.fit(bad, model.frame(d))
    assert model.fit(replace(pair[0], uv=np.array([1, 2])), model.frame(d)) is None
    assert model.fit(pair[0], model.frame(pair[0].axes[0])) is None
    with pytest.raises(ValueError):
        model.frame(np.zeros(3))


def test_rotation_reversal_axis_swap():
    pair, d = trial.simulate(144, "perpendicular")
    r = Rotation.from_rotvec([0.7, -1, 0.81]).as_matrix()
    state, fits = model.evaluate(pair, d)
    assert all(f is not None for f in fits)
    for alternate, axis in [
        ([replace(m, axes=m.axes @ r.T) for m in pair], r @ d),
        (pair, -d),
        (
            [
                replace(
                    m, axes=m.axes[[1, 0, 2]], pixels=m.pixels.T, pitch=m.pitch[::-1], uv=m.uv[::-1]
                )
                for m in pair
            ],
            d,
        ),
    ]:
        other, checks = model.evaluate(alternate, axis)
        assert other == state
        for a, b, m in zip(fits, checks, pair, strict=True):
            pa = np.zeros_like(m.pixels, float)
            pb = pa.copy()
            pa[a.region] = a.prediction
            pb[b.region] = b.prediction
            if alternate[0].pixels is not pair[0].pixels:
                pb = pb.T
            np.testing.assert_allclose(pa, pb, atol=1e-9)


def test_no_training_on_hidden_pixels():
    pair, d = trial.simulate(144, "perpendicular")
    basis = model.frame(d)
    plane = pair[0]
    keep, xy, fold, points = model.geometry(plane, basis)
    train = fold != 1
    b = np.c_[np.ones(len(xy)), xy]
    y = 1 - plane.pixels.ravel()[keep] / 255.0
    before = model.solve(points, b, y, train)
    y[~train] = 1 - y[~train]
    after = model.solve(points, b, y, train)
    assert before is not None
    np.testing.assert_array_equal(before[0], after[0])


def test_parallel_transport_and_veto_only():
    a = np.array([0.0, 0.0, 1.0])
    b = np.array([0.12, -0.1, 1.0])
    np.testing.assert_allclose(model.transport(b, a) @ model.transport(a, b), np.eye(2), atol=1e-12)
    assert model.transport(a, [1, 0, 0]) is None
    for state in ("widening", "unresolved", "mismatch"):
        assert model.consensus([(a, state, [])], 0) == state
    rows = [[{"slice": i}, {"slice": 10 - i}] for i in range(3)]
    assert review.consecutive(rows)
    rows[2][0]["slice"] = 0
    assert not review.consecutive(rows)


def test_demo_reuses_the_same_pixels_and_vertices():
    old = review.profile_review.unpack(projection_demo.DEMO.read_text())
    new = review.profile_review.unpack(projection_demo.page())
    assert new["parts"] == old["parts"] and new["synthetic"]
    for key, row in new["paths"].items():
        assert len(row["projections"]) == len(row["pairs"])
        for pair in row["pairs"]:
            for hit in pair:
                hit.pop("check")
        assert row["pairs"] == old["paths"][key]["pairs"]


def test_bound_centre_and_pitch():
    hit = {"pic": review.encoded(np.zeros((36, 36), "u1")), "uv": [16.5, 16.5], "pitch": [1, 1]}
    line = np.array([[19, 19, -1], [19, 19, 1]], float)
    point = {"xyz": [19, 19, 0], "uv": [19, 19]}
    review.crossing((np.eye(4), 2), hit, point, line, 0)
    for bad in (dict(hit, uv=[15.5, 16.5]), dict(hit, pitch=[1, 1.2])):
        with pytest.raises(ValueError):
            review.crossing((np.eye(4), 2), bad, point, line, 0)
