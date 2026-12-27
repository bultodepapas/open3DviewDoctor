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
from trasluz.modeler.merge import (
    AGENT_GLB,
    AGENT_RECORD,
    ILLUSTRATIONS_GLB,
    AgentModel,
    audit_state,
    merge,
)
from trasluz.modeler.workspace import Modelling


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
        "measured": 1, "modelled": 1, "illustration": 0, "inferred": 0, "rejected": 1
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


def test_an_illustration_is_in_a_file_of_its_own(run, tmp_path):
    """Whoever opens the model elsewhere sees neither the words over it nor that it is off."""
    space = Modelling.create(tmp_path / "ws", run, {"s1": "tube"}, made_by="a", opened_by="b")
    ghost = [{"name": "ghost", "parameters": {"length_mm": 12}}]
    space.apply("s1", ghost, part="ghost1", keep_modelled=True)
    folder = tmp_path / "agent"
    record = merge(run, space.candidate(), folder)
    assert set(nodes_of(folder)[0]) == set(run.shown())
    drawn, asset = read_glb(folder / ILLUSTRATIONS_GLB)
    assert list(drawn) == ["tube__ghost1"] and asset["illustrations"] is True
    assert drawn["tube__ghost1"].extras["tier"] == "D"
    (part,) = next(s for s in record.structures if s.key == "tube").parts
    assert (part.node, part.file) == ("tube__ghost1", ILLUSTRATIONS_GLB)
    assert record.illustrations.sha256 == verify_sidecar(folder / ILLUSTRATIONS_GLB)
    assert AgentModel.load(folder) == record

    data = bytearray((folder / ILLUSTRATIONS_GLB).read_bytes())
    data[-5] ^= 1
    (folder / ILLUSTRATIONS_GLB).write_bytes(data)
    with pytest.raises(HashMismatch):
        AgentModel.load(folder)
    space.drop("s1", "ghost1")  # the next version has none, and the old file goes
    again = merge(run, space.candidate(), folder)
    assert again.illustrations is None and AgentModel.load(folder) == again
    names = (AGENT_GLB, AGENT_RECORD)
    assert {p.name for p in folder.iterdir()} == {*names, *(f"{n}.sha256" for n in names)}


@pytest.mark.parametrize(
    "decision", ["no_objection", "care", "correct", "reject", "rejected_before"]
)
def test_an_audit_can_only_take_away(run, handed_in, tmp_path, decision):
    plain = merge(run, handed_in, tmp_path / "plain")
    audited = merge(
        run, handed_in, tmp_path / "audited",
        audit={(k, "main"): decision for k in ("block", "ball_left", "rod")},
    )  # fmt: skip
    tiers, states = list(Tier), [None, State.NOT_RELIABLE, State.CARE, State.CONSISTENT]
    for a, b in zip(plain.structures, audited.structures, strict=True):
        for p, q in zip(a.parts, b.parts, strict=True):
            if decision not in ("no_objection", "care") or p.node is None:
                assert q.node is None and q.decision == "rejected"
            else:
                assert q.decision == p.decision and tiers.index(q.tier) >= tiers.index(p.tier)
                assert states.index(q.state) <= states.index(p.state)
    if decision not in ("no_objection", "care"):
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
