"""Synthetic stage boundaries for the paired viewer."""

import base64
import copy
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace

import nerve_view
import numpy as np
import profile_review as review
import profile_trial as trial
import pytest
from PIL import Image

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.mesh import TriangleMesh

HERE = Path(__file__).resolve().parent


def test_bound_result():
    result = json.loads((HERE / "support-results/patterns.json").read_bytes())
    for name, digest in result["code_sha256"].items():
        assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == digest
    assert result["seeds"] == [min(trial.SEEDS), max(trial.SEEDS)]
    for version in ["cases", "without_symmetry"]:
        groups = result[version]
        assert set(groups) == set(trial.CASES)
        assert groups["alias"] == groups["single"]
        assert all(sum(v.values()) == len(trial.SEEDS) for v in groups.values())


def test_geometry_checks_points_faces_and_kind():
    node = SimpleNamespace(
        points=np.eye(3) * 0.002,
        triangles=np.array([[0, 1, 2]]),
        extras={"tier": "D", "state": "check_with_care"},
    )
    mesh = TriangleMesh(gltf_m_to_lps_mm(node.points), node.triangles)
    item = nerve_view.geometry(mesh, "cord")
    review.check_node(node, item, "cord")
    with pytest.raises(ValueError):
        review.check_node(node, item, "organ")
    node.triangles = node.triangles[:, ::-1]
    with pytest.raises(ValueError):
        review.check_node(node, item, "cord")
    node.triangles = mesh.triangles
    node.points[0, 0] += 1e-4
    with pytest.raises(ValueError):
        review.check_node(node, item, "cord")


def test_match_preserves_crops_and_refuses_a_swapped_plane():
    hits = []
    pair = []
    for i, key in enumerate(["t1", "source"]):
        y, q, p = trial.patch(42, "stripe", i)
        buffer = io.BytesIO()
        Image.fromarray(y).save(buffer, format="PNG")
        hits.append({"card": i + 1, "index": i, "series": key, "xyz": [0, 0, i], "slice": i + 3})
        pair.append(
            {
                "xyz": [0, 0, i],
                "slice": i + 3,
                "uv": q.tolist(),
                "pitch": p.tolist(),
                "pic": base64.b64encode(buffer.getvalue()).decode(),
            }
        )
    row = {"status": "prior", "pairs": [pair]}
    record = {"reason": "prior", "before": {"hits": hits}, "pairs": [[1, 2, 0, 1]]}
    review.check_pairs(record, row)
    old = copy.deepcopy(pair)
    data = review.patterns({"paths": {"guide": row}})
    assert pair == old and row["patterns"] == ["competing"]
    assert review.unpack(nerve_view.render(data))["paths"] == data["paths"]
    pair.reverse()
    with pytest.raises(ValueError):
        review.check_pairs(record, row)
