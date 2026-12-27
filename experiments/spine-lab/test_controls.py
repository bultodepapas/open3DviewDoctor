import json
from types import SimpleNamespace

import numpy as np
import operator_api
import pytest
from axial import deform
from jsonschema import ValidationError
from paired import dist
from surface import iso

from trasluz.core.volume import Volume


def test_finish_is_fixed_and_does_not_read_study_or_development(tmp_path, monkeypatch):
    bodies = []
    settings = {"relax_passes": 2, "relax_factor": 0.15, "view": "three_quarter"}

    def provider(cfg):
        assert cfg.kind == "deepseek"

        def encode(request):
            assert "PRIVATE" not in repr(request)
            bodies.append(request)
            return b""

        call = SimpleNamespace(name="finish", arguments=json.dumps(settings))

        def send(body):
            return SimpleNamespace(calls=(call,), model=cfg.model, tokens={})

        return SimpleNamespace(tool_format="openai", encode=encode, send=send)

    monkeypatch.setattr(operator_api, "make_provider", provider)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "PRIVATE-key-synthetic")
    for name in ["A", "B"]:
        out = tmp_path / name
        out.mkdir()
        (out / "development.json").write_text("PRIVATE-" + name)
        operator_api.ask("finish", out)
    assert len(bodies) == 2 and bodies[0] == bodies[1]
    settings["relax_passes"] = 50
    with pytest.raises(ValidationError):
        operator_api.ask("finish", tmp_path)
    assert not (tmp_path / "finish.json").exists()


def test_only_common_coverage_survives_all_repeats():
    row = {"a": {"on_edge": 0.32, "displaced": 0.11}, "b": {"on_edge": 0.4, "displaced": 0.21}}
    partial = {**row, "b": None}
    data = {"image": {"reference": [row, partial], "final": [row, row]}}
    result = dist(data)["image"]
    assert result["parts"] == ["a"]
    assert result["delta_min"] == result["delta_max"] == 0


def test_shared_displacement_bound_and_identity_on_uniform_images():
    x, y, z = np.indices((30, 30, 30))
    field = 49 - ((x - 15.1) ** 2 + (y - 14.8) ** 2 + (z - 14.9) ** 2)
    v = Volume(np.zeros_like(x, dtype="f"), np.eye(4))
    mesh = iso(field, v, np.zeros(3))
    parts = {"one": mesh, "two": mesh}
    same = deform(parts, [(v, np.eye(4))], 1)
    np.testing.assert_allclose(same["one"].points, mesh.points)
    moved = deform(parts, [(v.with_data((field > 5).astype("f")), np.eye(4))], 5)
    np.testing.assert_allclose(moved["one"].points, moved["two"].points)
    step = np.linalg.norm(moved["one"].points - mesh.points, axis=1)
    assert 0 < step.max() <= 0.35001
