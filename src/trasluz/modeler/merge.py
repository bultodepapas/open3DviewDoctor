"""Write the agent's version of the model beside the measured one.

    OUT_DIR/model-agent.glb                 every structure of model.glb: the accepted parts of the
                                            candidate, and the measured surface wherever nothing was
                                            accepted. Never an illustration
    OUT_DIR/model-agent-illustrations.glb   what the images do not confirm (tier D): what continues
                                            past the scan, and what was inferred inside it. Every node
                                            says which in its extras. Only if there is any
    OUT_DIR/agent-model.json                what each part counts as, why, and in which words

The candidate is judged again here, from its files. The measured model is not touched. An audit can
only take away: a part it rejects falls back to the measured surface.
"""

from __future__ import annotations

import json
import struct
import tempfile
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.hashing import (
    HashMismatch,
    sha256_file,
    sidecar_path,
    verify_sidecar,
    write_sidecar,
)
from trasluz.core.structures import State, Structure, Tier
from trasluz.export import GlbStructure, write_glb
from trasluz.run import GLB_NAME, REPORT_NAME

from . import phrases, rules
from .classes import INFERRED, classify
from .records import (
    MAIN,
    Basis,
    CandidateManifest,
    Decision,
    HeldOut,
    PartVerdict,
    Role,
    Step,
    Worker,
    read_mesh,
)
from .rundir import RunFolder
from .verify import verify

AGENT_GLB = "model-agent.glb"
#: A file of its own: whoever opens the model elsewhere sees neither the words over an illustration
#: nor that it is off by default (docs/design.md, "Tier D").
ILLUSTRATIONS_GLB = "model-agent-illustrations.glb"
AGENT_RECORD = "agent-model.json"
#: What goes into that file and never into the model itself.
UNCONFIRMED = ("illustration", "inferred")

AuditDecision = Literal["no_objection", "care", "correct", "reject"]
#: ``rejected_before``: an earlier form of the part was rejected and the new one was not looked at.
InForce = AuditDecision | Literal["rejected_before"]
AuditState = Literal["not_audited", "no_objection", "lowered", "correction_wanted"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Said(_Model):
    code: str
    text: dict[str, str]


class PartRecord(_Model):
    """One part. ``node`` is its name in ``file``; None: it is not used."""

    node: str | None
    file: str | None = Field(default=None, description="From 0.2 on. None: the part is not used.")
    part: str
    role: Role
    decision: Decision
    tier: Tier | None
    state: State | None
    modelled_by_ai: bool
    text: dict[str, str]
    reasons: list[Said]
    cautions: list[Said]
    history: list[Step]
    held_out: HeldOut | None = Field(default=None, description="From 0.4 on.")
    reference: dict[str, str | int | None] | None = Field(
        default=None, description="From 0.4 on. Source and licence of the reference shape, if any."
    )
    basis: Basis | None = Field(
        default=None, description="From 0.5 on. What an inferred part rests on. None: another kind."
    )
    numbers: dict[str, float | int | bool | str | None]


class StructureRecord(_Model):
    key: str
    shown: Literal["measured", "agent"] = Field(
        description="Where the structure's own surface in model-agent.glb comes from."
    )
    parts: list[PartRecord] = Field(default_factory=list, description="What the agent handed in.")


class Illustrations(_Model):
    file: str = ILLUSTRATIONS_GLB
    sha256: str


class AgentModel(_Model):
    schema_version: str = "0.5"
    rules_version: str
    made_by: str
    measured_model: str = GLB_NAME
    measured_model_sha256: str | None
    model: str = AGENT_GLB
    model_sha256: str
    illustrations: Illustrations | None = Field(
        default=None, description="The file with the parts of tier D. None: there are none."
    )
    changed: bool = Field(description="False: nothing was accepted, the shapes are the measured ones.")
    audit: AuditState
    note: dict[str, str]
    audit_text: dict[str, str]
    counts: dict[Decision, int]
    structures: list[StructureRecord]
    # From 0.3 on: who made it. In an older record none of this is known.
    version: int | None = Field(default=None, description="Its folder's number, see versions.py.")
    modellers: list[Worker] = Field(default_factory=list, description="Empty: not known.")
    auditors: list[Worker] = Field(
        default_factory=list,
        description="Whose decisions hold for this version. Empty: nobody's, or not known whose.",
    )
    steps: int | None = Field(default=None, description="Results that were judged on the way.")
    steps_kept: int | None = None
    submission: int | None = Field(default=None, description="Of its workspace, from 1 on.")
    audit_rounds: int | None = Field(
        default=None, description="Rounds of audit in its workspace up to now."
    )

    @classmethod
    def load(cls, folder: str | Path) -> AgentModel:
        """Read and check both files of an agent's version."""
        folder = Path(folder)
        verify_sidecar(folder / AGENT_RECORD)
        found = cls.model_validate_json((folder / AGENT_RECORD).read_text(encoding="utf-8"))
        if sha256_file(folder / AGENT_GLB) != found.model_sha256:
            raise HashMismatch(f"{AGENT_GLB} is not the file its record names")
        more = found.illustrations
        if more and sha256_file(folder / ILLUSTRATIONS_GLB) != more.sha256:
            raise HashMismatch(f"{ILLUSTRATIONS_GLB} is not the file its record names")
        return found


def _said(section: str, codes: list[str]) -> list[Said]:
    return [Said(code=c, text=phrases.say(section, c)) for c in codes]


_WHY = {
    "reject": "auditor_rejected",
    "rejected_before": "auditor_rejected_before",
    "correct": "auditor_asks_correction",
}


def _audited(v: PartVerdict, decision: InForce | None) -> PartVerdict:
    """An audit lowers. Nothing in here can raise a decision, a tier or a state."""
    if v.decision == "rejected" or decision in (None, "no_objection"):
        return v
    if decision == "care":
        lowered = State.CARE if v.state is State.CONSISTENT else v.state
        return v.model_copy(update={"state": lowered, "cautions": [*v.cautions, "auditor_doubts"]})
    return v.model_copy(
        update={
            "decision": "rejected", "tier": None, "state": None, "modelled_by_ai": False,
            "reasons": [*v.reasons, _WHY[decision]],
        }
    )  # fmt: skip


def audit_state(
    audit: dict[tuple[str, str], InForce] | None, parts: list[tuple[str, str]]
) -> AuditState:
    """What may be said about the audit as a whole. ``parts``: everything that was handed in."""
    said = [(audit or {}).get(p) for p in parts]
    if "correct" in said:
        return "correction_wanted"
    if None in said or not said:
        return "not_audited"
    return "no_objection" if set(said) == {"no_objection"} else "lowered"


def merge(
    run: RunFolder,
    candidate: str | Path,
    out_dir: str | Path,
    *,
    audit: dict[tuple[str, str], InForce] | None = None,
    auditors: list[Worker] | None = None,
    audit_rounds: int | None = None,
    version: int | None = None,
) -> AgentModel:
    """Judge the candidate, apply the audit and write both files."""
    verify_sidecar(run.path / GLB_NAME)
    verdict = verify(run, candidate)
    manifest = CandidateManifest.load(candidate)
    items: list[GlbStructure] = []
    drawn: list[GlbStructure] = []
    marks: dict[str, dict] = {}
    records = []
    counts: dict[Decision, int] = dict.fromkeys(
        ("measured", "modelled", "illustration", "inferred", "rejected"), 0
    )
    for key in run.shown():
        structure, said = run.structure(key), run.said(key)
        own = StructureRecord(key=key, shown="measured")
        for given in (p for p in manifest.parts if p.key == key):
            v = _audited(verdict.part(key, given.part), (audit or {}).get((key, given.part)))
            counts[v.decision] += 1
            node = None
            if v.decision != "rejected":
                node = key if v.part == MAIN else f"{key}__{v.part}"
                (drawn if v.decision in UNCONFIRMED else items).append(
                    GlbStructure(
                        _named(structure, node),
                        read_mesh(Path(candidate) / given.file, given.sha256),
                        v.tier,
                        v.state,
                        partial=bool(said.touches_scan_edge) and v.part == MAIN,
                    )
                )
                marks[node] = {
                    "source": "agent", "part": v.part, "part_of": key, "role": v.role,
                    "decision": v.decision, "modelled_by_ai": v.modelled_by_ai,
                }  # fmt: skip
                if v.decision == "inferred":
                    said_so = phrases.decision(v.decision, v.reasons, v.basis.people)
                    marks[node] |= {
                        "basis": v.basis.kind, "text_en": said_so["en"], "text_es": said_so["es"],
                    }  # fmt: skip
                if v.part == MAIN:
                    own.shown = "agent"
            own.parts.append(
                PartRecord(
                    node=node, file=_file_of(v), part=v.part, role=v.role, decision=v.decision,
                    tier=v.tier,
                    state=v.state, modelled_by_ai=v.modelled_by_ai,
                    text=phrases.decision(v.decision, v.reasons, v.basis and v.basis.people), reasons=_said("reason", v.reasons),
                    cautions=_said("caution", v.cautions), history=given.history, held_out=given.held_out,
                    reference=given.reference, basis=v.basis, numbers=v.numbers,
                )
            )  # fmt: skip
        if own.shown == "measured":
            items.append(
                GlbStructure(
                    structure, run.measured(key), said.tier, said.state,
                    partial=bool(said.touches_scan_edge),
                )
            )  # fmt: skip
            marks[key] = {
                "source": "measured", "part": MAIN, "part_of": key, "role": "surface",
                "decision": "measured", "modelled_by_ai": False,
            }  # fmt: skip
        records.append(own)

    final = Path(out_dir)
    final.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(dir=final.parent, prefix=".agent-"))
    audited = audit_state(audit, [(p.key, p.part) for p in manifest.parts])
    changed = any(p.node is not None for r in records for p in r.parts)
    extras = {
        "agent_version": True,
        "measured_model_sha256": run.model_sha256,
        "fidelity_report_sha256": sha256_file(run.path / REPORT_NAME),
        "rules_version": rules.VERSION,
        "audit": audited,
        "limits": list(run.report.acquisition.limits),
        "best_possible_tier": run.report.best_possible_tier.value,
        "agent_note_en": phrases.say("note", "agent_version")["en"],
        "agent_note_es": phrases.say("note", "agent_version")["es"],
    }
    for some, name in ((items, AGENT_GLB), (drawn, ILLUSTRATIONS_GLB)):
        if some:
            write_glb(some, out / name, asset_extras=extras | {"illustrations": name != AGENT_GLB})
            add_node_extras(out / name, marks, _classes(run, some, marks))
            write_sidecar(out / name)
    record = AgentModel(
        rules_version=rules.VERSION,
        made_by=manifest.made_by,
        measured_model_sha256=run.model_sha256,
        model_sha256=sha256_file(out / AGENT_GLB),
        illustrations=(
            Illustrations(sha256=sha256_file(out / ILLUSTRATIONS_GLB)) if drawn else None
        ),
        changed=changed,
        audit=audited,
        note=phrases.say("note", "agent_version" if changed else "nothing_accepted"),
        audit_text=phrases.say("audit", audited),
        counts=counts,
        structures=records,
        version=version,
        modellers=manifest.modellers,
        auditors=auditors or [],
        steps=manifest.steps,
        steps_kept=manifest.steps_kept,
        submission=manifest.submission,
        audit_rounds=audit_rounds,
    )
    path = out / AGENT_RECORD
    path.write_text(record.model_dump_json(indent=2) + "\n", encoding="utf-8")
    write_sidecar(path)
    # The record names the hash of the model, so a reader between two moves sees a mismatch.
    for f in sorted(out.iterdir()):
        f.replace(final / f.name)
    if not drawn:  # one from an earlier version
        for path in (final / ILLUSTRATIONS_GLB, sidecar_path(final / ILLUSTRATIONS_GLB)):
            path.unlink(missing_ok=True)
    out.rmdir()
    return record


def _file_of(v: PartVerdict) -> str | None:
    if v.decision == "rejected":
        return None
    return ILLUSTRATIONS_GLB if v.decision in UNCONFIRMED else AGENT_GLB


def _named(structure: Structure, node: str) -> Structure:
    """An added part is a node of its own and keeps the names of the structure it belongs to."""
    return structure if node == structure.key else structure.model_copy(update={"key": node})


def _classes(
    run: RunFolder, items: list[GlbStructure], marks: dict[str, dict]
) -> dict[str, np.ndarray]:
    """What each point of each surface rests on, by ``classes.classify``. Past the scan, and
    for an inferred part: nothing."""
    found = {}
    for item in items:
        name, mesh = item.structure.key, item.mesh
        if marks[name]["role"] in ("ghost", "completion", "inferred"):
            found[name] = np.full(len(mesh.points), INFERRED)
        else:
            found[name] = classify(mesh.points, [run.evidence(marks[name]["part_of"])]).of
    return found


def add_node_extras(
    path: Path, extras: dict[str, dict], classes: dict[str, np.ndarray] | None = None
) -> None:
    """Add fields to ``extras`` of named nodes in a GLB, and the class of every point as the
    attribute ``_EVIDENCE``: 0 seen, 1 between, 2 inferred (``classes.py``). What the file holds
    already is copied unchanged."""
    raw = path.read_bytes()
    size = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20 : 20 + size])
    binary = raw[28 + size : 28 + size + struct.unpack_from("<I", raw, 20 + size)[0]]
    for node in doc["nodes"]:
        node.setdefault("extras", {}).update(extras.get(node["name"], {}))
        of = (classes or {}).get(node["name"])
        if of is None:
            continue
        binary += b"\0" * (-len(binary) % 4)
        data = of.astype("<f4").tobytes()
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(data), "target": 34962})
        doc["accessors"].append(
            {"bufferView": len(doc["bufferViews"]) - 1, "componentType": 5126, "count": len(of),
             "type": "SCALAR"}
        )  # fmt: skip
        attributes = doc["meshes"][node["mesh"]]["primitives"][0]["attributes"]
        attributes["_EVIDENCE"] = len(doc["accessors"]) - 1
        binary += data
    binary += b"\0" * (-len(binary) % 4)
    doc["buffers"][0]["byteLength"] = len(binary)
    text = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    text += b" " * (-len(text) % 4)
    rest = struct.pack("<I", len(binary)) + b"BIN\0" + binary
    head = struct.pack("<4sII", raw[:4], 2, 20 + len(text) + len(rest))
    path.write_bytes(head + struct.pack("<I", len(text)) + raw[16:20] + text + rest)


__all__ = ["AGENT_GLB", "AGENT_RECORD", "ILLUSTRATIONS_GLB", "AgentModel", "merge"]
