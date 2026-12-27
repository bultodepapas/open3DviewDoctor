"""A synthetic report. Nothing in it was measured on a person; the volumes are round
inputs chosen so that the expected text follows from the formatting rule."""

import json
from pathlib import Path

import pytest

from trasluz.core.gates import GateResult, Outcome
from trasluz.core.report import Acquisition, FidelityReport, MeshFacts, StructureReport
from trasluz.core.structures import State, Tier
from trasluz.explain import build_facts, build_request

FIXTURES = Path(__file__).parent / "fixtures"


def gate(number, check, outcome=Outcome.PASS, kind="soft", structure=None):
    # The message is free text, so it must never reach the payload.
    return GateResult(gate=number, check=check, kind=kind, outcome=outcome, structure=structure,
                      message="FREE-TEXT-MESSAGE 123")


def mesh(volume):
    return MeshFacts(n_points=100, n_triangles=196, watertight=True, mask_volume_mm3=volume,
                     mesh_volume_mm3=volume * 0.99, volume_change_pct=-1.0,
                     deviation_p95_mm=0.4, deviation_max_mm=0.9)


@pytest.fixture
def report():
    ok = [gate(3, "components"), gate(5, "round_trip", kind="hard")]
    return FidelityReport(
        pipeline_version="test",
        source=[],
        acquisition=Acquisition(
            modality="MR", shape=(10, 20, 30), voxel_size_mm=(0.5, 0.5, 4.4), slice_axis=2,
            slice_spacing_mm=4.4, largest_voxel_side_mm=4.4,
            limits=["FREE-TEXT-LIMIT 2019"],
        ),
        best_possible_tier=Tier.B,
        study_gates=[gate(1, "spacing", kind="hard"), gate(2, "affine", kind="hard")],
        structures=[
            StructureReport(key="femur_left", label=1, clinical_name="Left femur",
                            name_en="left thigh bone", name_es="fémur izquierdo", side="left",
                            tier=Tier.A, state=State.CONSISTENT, volume_mm3=250_000.0,
                            touches_scan_edge=False, mesh=mesh(250_000.0), gates=ok),
            StructureReport(key="femur_right", label=2, clinical_name="Right femur",
                            name_en="right thigh bone", name_es="fémur derecho", side="right",
                            tier=Tier.B, state=State.CARE, volume_mm3=120_500.0,
                            touches_scan_edge=True, mesh=mesh(120_500.0),
                            reasons=["FREE-TEXT-REASON 7"],
                            gates=[gate(3, "touches_scan_edge", Outcome.WARN)]),
            StructureReport(key="liver", label=3, clinical_name="Liver", name_en="liver",
                            name_es="hígado", tier=Tier.B, state=State.CARE,
                            volume_mm3=1_482_700.0, touches_scan_edge=False,
                            gates=[gate(3, "components", Outcome.WARN),
                                   gate(4, "second_model", Outcome.NOT_RUN)]),
            StructureReport(key="kidney_left", label=4, clinical_name="Left kidney",
                            name_en="left kidney", name_es="riñón izquierdo", side="left",
                            tier=Tier.B, state=State.NOT_RELIABLE, volume_mm3=99_000.0,
                            gates=[gate(5, "round_trip", Outcome.FAIL, kind="hard")]),
        ],
        not_assessed=["menisci", "FREE-TEXT-ITEM of John Smith"],
    )


@pytest.fixture
def facts(report):
    return build_facts(report)


@pytest.fixture
def request_patient(facts):
    return build_request(facts, audience="patient")


@pytest.fixture
def good():
    """A hand-written answer to the patient request, as a dict. The id is filled in by tests."""
    return json.loads((FIXTURES / "good_patient.json").read_text(encoding="utf-8"))
