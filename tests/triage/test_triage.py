"""Triage works on the ingest record alone, so the tests write records and no images."""

import numpy as np
import pytest

from trasluz.core.gates import GateResult, Outcome
from trasluz.core.structures import Tier
from trasluz.ingest import SeriesRecord, StackRecord, StudyRecord
from trasluz.triage import TriageRecord, triage

PLANES = {  # columns: directions of the i, j and k axes in LPS
    "axial": np.eye(3),
    "sagittal": np.array([[0, 0, -1], [1, 0, 0], [0, -1, 0]], dtype=float),
    "coronal": np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=float),
}


def gate(check, outcome, kind="hard", message="A sentence.", **values):
    return GateResult(
        gate=1, check=check, kind=kind, outcome=outcome, message=message, values=values
    )


def stack(plane="axial", shape=(512, 512, 200), voxel=(0.7, 0.7, 1.0), centre=(0, 0, 0), **kw):
    affine = np.eye(4)
    affine[:3, :3] = PLANES[plane] * np.array(voxel)
    affine[:3, 3] = np.array(centre) - affine[:3, :3] @ ((np.array(shape) - 1) / 2)
    fields = {
        "stack_id": "",
        "usable": True,
        "n_slices": shape[2],
        "shape": shape,
        "voxel_size_mm": voxel,
        "largest_voxel_side_mm": max(voxel),
        "slice_axis": 2,
        "affine_lps": affine.tolist(),
        "orientation": plane,
    }
    return StackRecord(**{**fields, **kw})


def study(*series, **kw):
    """Each argument: (series fields, list of stacks)."""
    records = []
    for n, (fields, stacks) in enumerate(series, start=1):
        for m, k in enumerate(stacks, start=1):
            k.stack_id = f"s{n:02d}-{m}"
        base = {
            "series_id": f"s{n:02d}",
            "source": "dicom",
            "modality": "CT",
            "n_files": 1,
            "n_frames": sum(k.n_slices for k in stacks),
            "encoding": "classic",
            "sha256": "0" * 64,
            "frame_of_reference_index": 1,
        }
        records.append(SeriesRecord(**{**base, **fields}, stacks=stacks))
    return StudyRecord(pipeline_version="0", readers={}, n_files_seen=1, series=records, **kw)


def test_thin_ct_wins_and_is_tier_a():
    t = triage(
        study(
            ({}, [stack(voxel=(0.7, 0.7, 5.0), shape=(512, 512, 60))]),
            ({}, [stack(voxel=(0.7, 0.7, 1.0), shape=(512, 512, 300))]),
        )
    )
    assert t.primary == "s02-1"
    assert t.best_possible_tier is Tier.A
    assert t.fusion == []
    assert t.candidate("s01-1").role == "alternative"
    assert t.candidate("s01-1").best_tier is Tier.B


@pytest.mark.parametrize(
    ("side", "tier"), [(1.25, Tier.A), (1.2502, Tier.A), (1.26, Tier.B), (3.0, Tier.B)]
)
def test_the_voxel_limit(side, tier):
    t = triage(study(({}, [stack(voxel=(0.7, 0.7, side))])))
    assert t.best_possible_tier is tier


def test_a_coarse_pixel_also_counts():
    assert triage(study(({}, [stack(voxel=(1.5, 1.5, 1.0))]))).best_possible_tier is Tier.B


def test_cap_from_gate_one_lowers_the_tier_and_says_why():
    why = gate(
        "lossless_pixels",
        Outcome.WARN,
        "soft",
        "The images were compressed with loss.",
        caps_tier="B",
    )
    t = triage(study(({}, [stack(tier_cap="B", gates=[why])])))
    assert t.best_possible_tier is Tier.B
    assert "compressed with loss" in t.reason


def test_unconfirmed_scale_is_b_and_not_to_scale():
    t = triage(study(({"source": "nifti", "modality": "OTHER"}, [stack(scale_confirmed=False)])))
    assert (t.best_possible_tier, t.to_scale) == (Tier.B, False)
    assert "not to scale" in t.reason


def test_images_without_any_scale_choose_nothing():
    bad = stack(usable=False, scale_confirmed=False, gates=[gate("scale_present", Outcome.FAIL)])
    t = triage(study(({}, [bad])))
    assert (t.primary, t.best_possible_tier, t.to_scale) == (None, Tier.B, False)


def _spine():
    # An invented routine spine protocol: no number here comes from a real study.
    sagittal = {"plane": "sagittal", "shape": (512, 512, 15), "voxel": (0.6, 0.6, 4.4)}
    common = {"modality": "MR", "spine": True}
    axial = [
        stack(shape=(384, 384, n), voxel=(0.5, 0.5, 4.4), centre=(0, 0, 70 - 35 * g))
        for g, n in enumerate((4, 4, 4, 4, 4))
    ]
    return study(
        ({**common, "sequence": "T2"}, [stack("coronal", (448, 448, 18), (0.7, 0.7, 4.4))]),
        ({**common, "sequence": "STIR"}, [stack(**sagittal)]),
        ({**common, "sequence": "T2"}, [stack(**sagittal)]),
        ({**common, "sequence": "T1"}, [stack(**sagittal)]),
        ({**common, "sequence": "T2"}, axial),
    )


def test_routine_spine_mri():
    t = triage(_spine())
    assert t.primary == "s03-1"  # sagittal T2
    assert t.best_possible_tier is Tier.B
    assert "4.40 mm" in t.reason
    assert set(t.fusion) == {"s01-1", "s02-1", "s04-1", *(f"s05-{n}" for n in range(1, 6))}


def test_a_spine_prefers_sagittal_slices_to_a_long_axial_series():
    # Invented: the axial series reaches further along its own slice axis and has more slices.
    common = {"modality": "MR", "spine": True, "sequence": "T2"}
    t = triage(
        study(
            (common, [stack("sagittal", (448, 448, 18), (0.7, 0.7, 5.0))]),
            (common, [stack(shape=(384, 384, 45), voxel=(0.5, 0.5, 5.0))]),
            ({**common, "sequence": "T1"}, [stack(shape=(384, 384, 45), voxel=(0.5, 0.5, 5.0))]),
        )
    )
    assert t.primary == "s01-1"
    # The same three series of another body part: the long axial series carries the model.
    other = {"modality": "MR", "spine": False, "body_part": "pelvis", "sequence": "T2"}
    t = triage(
        study(
            (other, [stack("sagittal", (448, 448, 18), (0.7, 0.7, 5.0))]),
            (other, [stack(shape=(384, 384, 45), voxel=(0.5, 0.5, 5.0))]),
            ({**other, "sequence": "T1"}, [stack(shape=(384, 384, 45), voxel=(0.5, 0.5, 5.0))]),
        )
    )
    assert t.primary == "s02-1"


def test_a_spine_named_in_another_language_counts_as_a_spine():
    # "COLUMNALUMBAR" holds no "SPINE": only the part code says what it is.
    told, untold = _spine(), _spine()
    for series in told.series:
        series.spine, series.body_part = False, "spine_low"
    for series in untold.series:
        series.spine = False
    assert triage(told).primary == "s03-1"
    points = {c.stack_id: c.points["plane"] for c in triage(told).candidates}
    before = {c.stack_id: c.points["plane"] for c in triage(untold).candidates}
    assert points["s03-1"] == before["s03-1"] + 60
    assert points["s01-1"] == before["s01-1"]  # coronal: nothing added


def test_other_coordinates_or_diffusion_are_not_for_fusion():
    mr = {"modality": "MR"}
    t = triage(
        study(
            ({**mr, "sequence": "T2"}, [stack()]),
            ({**mr, "sequence": "T1", "frame_of_reference_index": 2}, [stack()]),
            ({**mr, "sequence": "DWI"}, [stack()]),
            ({**mr, "sequence": "T1"}, [stack(centre=(0, 0, 900))]),
        )
    )
    assert t.primary == "s01-1"
    assert t.fusion == []
    assert len(t.candidates) == 4


@pytest.mark.parametrize("flag", ["localizer", "reformat"])
def test_rejected_series(flag):
    t = triage(study(({flag: True}, [stack()])))
    assert t.primary is None
    assert t.best_possible_tier is None
    assert t.candidates[0].role == "rejected"


def test_pet_never_outranks_ct():
    pet = stack(shape=(168, 168, 300), voxel=(2.0, 2.0, 2.0))
    t = triage(study(({"modality": "PT"}, [pet]), ({}, [stack(voxel=(1.0, 1.0, 5.0))])))
    assert t.primary == "s02-1"
    assert t.candidate("s01-1").role == "rejected"


def test_failed_stack_is_rejected_with_its_reason():
    failed = gate("no_missing_slices", Outcome.FAIL, message="Slices are missing.")
    t = triage(study(({}, [stack(usable=False, gates=[failed])]), ({}, [stack()])))
    assert t.primary == "s02-1"
    assert t.candidate("s01-1").reason == "Slices are missing."


def test_study_level_failure_stops_triage():
    s = study(({}, [stack()]), study_gates=[gate("one_person", Outcome.FAIL)])
    t = triage(s)
    assert t.primary is None
    assert t.candidates == []


def test_record_round_trip(tmp_path):
    t = triage(_spine())
    t.save(tmp_path / "t.json")
    assert TriageRecord.load(tmp_path / "t.json") == t


@pytest.mark.parametrize(
    ("slices", "step", "chosen"),
    [(3, 5.0, False), (9, 5.0, False), (12, 0.5, False), (10, 1.0, True)],
)
def test_too_few_slices_or_too_little_depth_carry_no_model(slices, step, chosen):
    t = triage(study(({}, [stack(voxel=(0.7, 0.7, step), shape=(512, 512, slices))])))
    assert (t.primary == "s01-1") is chosen
    if not chosen:
        assert t.primary is None and t.best_possible_tier is None
        assert t.candidate("s01-1").role == "alternative"
        assert "thin slab" in t.reason


def test_a_thin_slab_does_not_win_over_a_coarser_full_scan():
    t = triage(
        study(
            ({}, [stack(voxel=(0.4, 0.4, 0.6), shape=(512, 512, 8))]),
            ({}, [stack(voxel=(0.7, 0.7, 5.0), shape=(512, 512, 60))]),
        )
    )
    assert t.primary == "s02-1"


def test_a_possible_projection_loses_to_ordinary_slices():
    doubt = gate("possibly_computed", Outcome.WARN, kind="soft", caps_tier="B")
    t = triage(
        study(
            ({}, [stack(voxel=(0.7, 0.7, 1.0), gates=[doubt], tier_cap="B")]),
            ({}, [stack(voxel=(0.7, 0.7, 3.0), shape=(512, 512, 80))]),
        )
    )
    assert t.primary == "s02-1"


def test_diffusion_loses_to_any_ordinary_contrast():
    mr = {"modality": "MR"}
    t = triage(
        study(
            ({**mr, "sequence": "DWI"}, [stack(voxel=(1.0, 1.0, 2.0), shape=(256, 256, 60))]),
            ({**mr, "sequence": "FLAIR"}, [stack(voxel=(0.9, 0.9, 6.0), shape=(256, 256, 24))]),
        )
    )
    assert t.primary == "s02-1"
