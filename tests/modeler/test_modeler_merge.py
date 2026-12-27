"""The agent's version of the model: what the files say, and that an audit only takes away."""

from __future__ import annotations

import json

import numpy as np
import pytest
from modeler_helpers import grown, moved
from test_modeler_verify import candidate

from trasluz.core.hashing import HashMismatch, sha256_file, verify_sidecar
from trasluz.core.structures import State, Tier
from trasluz.export.glb import read_glb
from trasluz.modeler.merge import AGENT_GLB, AGENT_RECORD, AgentModel, audit_state, merge


@pytest.fixture(scope="module")
def handed_in(run, tmp_path_factory):
    """One part kept, one modelled, one rejected; ball_right was not touched."""
    m = run.measured
    return candidate(
        run,
        tmp_path_factory.mktemp("merge") / "c",
        {
            ("block", "main"): grown(m("block"), 0.05),
            ("ball_left", "main"): grown(m("ball_left"), 0.4),
            ("rod", "main"): moved(m("rod"), [3, 0, 0]),
        },
    )


def nodes_of(folder):
    return read_glb(folder / AGENT_GLB)


def test_each_structure_is_there_once_with_its_marks(run, handed_in, tmp_path):
    before = sha256_file(run.path / "model.glb")
    record = merge(run, handed_in, tmp_path / "agent")
    nodes, asset = nodes_of(tmp_path / "agent")
    assert set(nodes) == set(run.shown())
    said = {k: (n.extras["source"], n.extras["decision"], n.extras["modelled_by_ai"], n.extras["tier"])
            for k, n in nodes.items()}  # fmt: skip
    assert said["block"] == ("agent", "measured", False, "B")
    assert said["ball_left"] == ("agent", "modelled", True, "C")
    assert said["rod"] == said["ball_right"] == ("measured", "measured", False, "B")
    assert nodes["ball_left"].extras["state"] == "check_with_care"
    assert asset["agent_version"] is True and asset["audit"] == "not_audited"
    assert asset["measured_model_sha256"] == before == sha256_file(run.path / "model.glb")
    assert record.changed and record.counts == {
        "measured": 1, "modelled": 1, "illustration": 0, "rejected": 1
    }  # fmt: skip
    rod = next(s for s in record.structures if s.key == "rod")
    assert rod.shown == "measured" and rod.parts[0].node is None and rod.parts[0].tier is None


def test_a_rejected_part_falls_back_to_the_measured_surface(run, handed_in, tmp_path):
    merge(run, handed_in, tmp_path / "agent")
    nodes, _ = nodes_of(tmp_path / "agent")
    ours, measured = nodes["rod"], run.measured("rod")
    assert np.array_equal(ours.triangles, measured.triangles)
    x, y, z = measured.points.T / 1000  # glTF: metres, y up
    assert np.allclose(ours.points, np.column_stack([x, z, -y]), atol=1e-6)


def test_the_files_are_checked_on_reading(run, handed_in, tmp_path):
    folder = tmp_path / "agent"
    written = merge(run, handed_in, folder)
    assert AgentModel.load(folder) == written
    verify_sidecar(folder / AGENT_GLB)
    assert not [p for p in folder.parent.iterdir() if p.name.startswith(".agent-")]
    record = json.loads((folder / AGENT_RECORD).read_text(encoding="utf-8"))
    for s in record["structures"]:
        for p in s["parts"]:
            for said in (p["text"], *(r["text"] for r in p["reasons"] + p["cautions"])):
                assert set(said) == {"en", "es"}
    data = bytearray((folder / AGENT_GLB).read_bytes())
    data[-5] ^= 1
    (folder / AGENT_GLB).write_bytes(data)
    with pytest.raises(HashMismatch):
        AgentModel.load(folder)


@pytest.mark.parametrize("decision", ["no_objection", "care", "correct", "reject"])
def test_an_audit_can_only_take_away(run, handed_in, tmp_path, decision):
    plain = merge(run, handed_in, tmp_path / "plain")
    audited = merge(
        run, handed_in, tmp_path / "audited",
        audit={(k, "main"): decision for k in ("block", "ball_left", "rod")},
    )  # fmt: skip
    tiers, states = list(Tier), [None, State.NOT_RELIABLE, State.CARE, State.CONSISTENT]
    for a, b in zip(plain.structures, audited.structures, strict=True):
        for p, q in zip(a.parts, b.parts, strict=True):
            if decision in ("correct", "reject") or p.node is None:
                assert q.node is None and q.decision == "rejected"
            else:
                assert q.decision == p.decision and tiers.index(q.tier) >= tiers.index(p.tier)
                assert states.index(q.state) <= states.index(p.state)
    if decision in ("correct", "reject"):
        assert not audited.changed and all(s.shown == "measured" for s in audited.structures)
        assert audited.note["en"].startswith("No change was accepted")


def test_what_is_said_about_the_audit_as_a_whole():
    a, b = ("x", "main"), ("y", "main")
    assert audit_state(None, [a]) == "not_audited"
    assert audit_state({a: "no_objection"}, [a, b]) == "not_audited"
    assert audit_state({a: "no_objection", b: "no_objection"}, [a, b]) == "no_objection"
    assert audit_state({a: "no_objection", b: "care"}, [a, b]) == "lowered"
    assert audit_state({a: "correct"}, [a, b]) == "correction_wanted"
    assert audit_state({}, []) == "not_audited"
