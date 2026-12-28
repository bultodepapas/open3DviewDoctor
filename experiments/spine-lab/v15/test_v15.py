"""Synthetic geometry, held-out pictures and local exchange regressions."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import session as trial
from evaluate import shared
from loft import RINGS, N, preview, stack
from produce import TRIALS, glb, world

from trasluz.agent.providers.standin import StandIn
from trasluz.mesh import mesh_stats


def invented():
    def row(y):
        return [30, 91, [y + 2, y, y, y - 1, y], [y + 18] * 5, 0.25, 3.5, 2.4, 2, 0, 1, 0.25, -1]

    return {"bands": [row(45), row(115)], "waists": [[3, 1]], "review": "Illustrative."}


def test_shared_faces_on_an_asymmetric_grid(tmp_path):
    mat = np.array([[0, 0, -2, 18], [0.6, 0, 0, -27], [0, -0.4, 0, 55], [0, 0, 0, 1]])
    m = world(invented(), mat)
    assert all(mesh_stats(x).watertight and mesh_stats(x).signed_volume_mm3 > 0 for x in m.values())
    count = N * RINGS + 1
    assert np.array_equal(m["disc_1"].points[count : count * 2], m["body_1"].points[:count])
    assert np.array_equal(m["disc_2"].points[:count], m["body_1"].points[count : count * 2])
    decoded = glb(tmp_path / "sample.glb", m, TRIALS[0])
    # Upper central control station and the slice offset must arrive in patient coordinates.
    np.testing.assert_allclose(decoded["disc_1"].points[0], [17.5, 9.3, 37], atol=0.0001)
    lines, _ = preview(invented())
    assert len(lines(0)) == 2 and not lines(5)


@pytest.mark.parametrize(
    "idx,value", [(4, 9), (5, 0), (6, False), (10, np.nan), (10, 0.9), (3, [2] * 5)]
)
def test_invalid_control_cannot_become_an_object(idx, value):
    design = invented()
    design["bands"][0][idx] = value
    with pytest.raises(ValueError):
        stack(design)


def test_held_out_panels_cannot_be_probed():
    im = Image.new("L", (260, 580))
    with pytest.raises(ValueError):
        trial.probe(im, 1, [10], [[20, 80]])
    assert trial.tool_def("A") == []
    assert [x["name"] for x in trial.tool_def("B")] == ["profile"]
    assert trial.tool_def("E") == []
    assert "Reference only" in trial.brief("E", TRIALS[-1])


def test_comparison_balances_levels_on_the_intersection():
    result = shared(
        {
            "a": {"d/x/1": 1, "d/x/2": 3, "b/y/1": 8, "a/x/1": 1000},
            "b": {"d/x/1": 2, "d/x/2": 2, "b/y/1": 4},
        }
    )
    assert result["means"] == {"a": 5, "b": 3}
    assert len(result["common"]) == 3


def test_projected_standin_pictures_and_replay(tmp_path, monkeypatch):
    # Exercise the real file provider on both initial pictures and repeated tool returns.
    class Fake(StandIn):
        def _await(self, path):
            req = json.loads(
                (path.parent / path.name.replace("response-", "request-")).read_bytes()
            )
            if len(req["request"]["messages"]) < 11:
                answer = {"type": "tool_use", "name": "project", "input": invented()}
            else:
                answer = {"type": "text", "text": json.dumps(invented())}
            reply = json.dumps({"request_id": req["request_id"], "content": [answer]}).encode()
            path.write_bytes(reply)
            return reply

    monkeypatch.setattr(trial, "inputs", lambda _: {})
    monkeypatch.setattr(
        trial, "sheet", lambda _, cards, lines=None: Image.new("L", (21, 30), int(bool(lines)))
    )
    out = tmp_path / "trial"
    trial.run(None, out, "D", Fake)
    assert len(list(out.glob("step-*.json"))) == 5
    assert trial.replay(None, out, "D") == 6
    (out / "step-1.json").write_text("{}")
    with pytest.raises(ValueError, match="Altered session"):
        trial.replay(None, out, "D")
