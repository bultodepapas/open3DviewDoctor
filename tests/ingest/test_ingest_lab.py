"""The owner's own lumbar MRI, in the lab container only.

Facts established before this code existed, from the viewer's metadata and from dcm2niix
v1.0.20241211: 13 files, 6 of them image series in multi-frame objects, JPEG Lossless; one
coronal T2 with 19 slices, three sagittal series with 17, two axial series with 27 slices in 5
angled groups. Measurements go to a JSON file outside the repository; it holds technical values
only.
"""

import json
import os
import tempfile
from pathlib import Path

import numpy as np
import pydicom
import pytest
from scipy.ndimage import map_coordinates

from trasluz.core.gates import Outcome
from trasluz.core.structures import Tier
from trasluz.core.volume import load_nifti
from trasluz.ingest import align, discover, ingest_study, linear_agreement
from trasluz.ingest.frames import read_image
from trasluz.ingest.geometry import slice_spacing
from trasluz.ingest.stacks import group_series
from trasluz.triage import triage

pytestmark = pytest.mark.lab

#: Suffix of the dcm2niix file, plane, contrast, matrix, slices.
CONVERTED = [
    ("COR_T2", "coronal", "T2", 672, 19),
    ("SAG_T2", "sagittal", "T2", 784, 17),
    ("SAG_STIR", "sagittal", "STIR", 672, 17),
    ("SAG_T1", "sagittal", "T1", 800, 17),
]


@pytest.fixture(scope="module")
def folder():
    # Found by pattern: the folder's full name says when and where the study was made.
    found = sorted(Path(os.environ["TRASLUZ_LAB_OWN"]).glob("*-mr-lumbar"))
    if not found:
        pytest.skip("the study is not in this container")
    return found[0]


@pytest.fixture(scope="module")
def ingested(folder):
    # Not pytest's own temporary folder: that one is kept after the run, and this is health data.
    with tempfile.TemporaryDirectory(dir=os.environ["TRASLUZ_LAB_WORK"], prefix="ingest-") as tmp:
        yield Path(tmp), ingest_study(folder / "dicom", tmp)


@pytest.fixture(scope="module")
def measured():
    values = {}
    yield values
    out = Path(os.environ["TRASLUZ_LAB_WORK"]).parent / "out" / "ingest"
    out.mkdir(parents=True, exist_ok=True)
    (out / "own-mr-measurements.json").write_text(json.dumps(values, indent=2) + "\n")


def find(study, plane, sequence):
    hits = [s for s in study.series if s.sequence == sequence and s.stacks[0].orientation == plane]
    assert len(hits) == 1, [(s.sequence, s.stacks[0].orientation) for s in study.series]
    return hits[0]


def test_series_are_found_and_other_objects_skipped(ingested, measured):
    _, study = ingested
    measured["skipped"] = study.skipped
    measured["transfer_syntax"] = sorted({s.transfer_syntax for s in study.series})
    assert study.n_files_seen == 13
    assert len(study.series) == 6
    assert sum(study.skipped.values()) == 7
    assert all(s.encoding == "multi-frame" for s in study.series)
    assert all("JPEG Lossless" in s.transfer_syntax for s in study.series)
    assert sorted(s.n_frames for s in study.series) == [17, 17, 17, 19, 27, 27]


@pytest.mark.parametrize(("suffix", "plane", "sequence", "matrix", "n_slices"), CONVERTED)
def test_geometry_and_voxels_match_dcm2niix(
    folder, ingested, measured, suffix, plane, sequence, matrix, n_slices
):
    out, study = ingested
    (stack,) = find(study, plane, sequence).stacks
    assert stack.usable, [g.check for g in stack.gates if g.stops_pipeline]
    assert stack.shape == (matrix, matrix, n_slices)
    assert stack.slice_thickness_mm == pytest.approx(4.0)
    (reference,) = (folder / "nifti").glob(f"*_{suffix}.nii.gz")
    ours, theirs = load_nifti(out / stack.volume_file), load_nifti(reference)
    alignment = align(theirs, ours)
    assert alignment is not None
    r = linear_agreement(ours.data, alignment.apply(theirs.data))
    measured[suffix] = {
        "shape": stack.shape,
        "voxel_size_mm": stack.voxel_size_mm,
        "largest_corner_distance_mm": alignment.max_corner_mm,
        "correlation": r,
        "axis_order": alignment.order,
        "axis_flipped": alignment.flip,
        "determinant_sign_ours": float(np.sign(ours.determinant)),
        "determinant_sign_dcm2niix": float(np.sign(theirs.determinant)),
        "gates_not_passed": {
            g.check: g.outcome.value for g in stack.gates if g.outcome is not Outcome.PASS
        },
    }
    assert alignment.max_corner_mm < 0.01
    assert r > 1 - 1e-6


@pytest.mark.parametrize("sequence", ["T1", "T2"])
def test_axial_series_split_into_angled_groups(ingested, measured, sequence):
    _, study = ingested
    stacks = find(study, "axial", sequence).stacks
    measured[f"axial_{sequence}"] = [
        {
            "n_slices": k.n_slices,
            "voxel_size_mm": k.voxel_size_mm,
            "angle_to_plane_deg": k.angle_to_plane_deg,
            "gates_not_passed": {
                g.check: g.outcome.value for g in k.gates if g.outcome is not Outcome.PASS
            },
        }
        for k in stacks
    ]
    assert len(stacks) == 5
    assert sum(k.n_slices for k in stacks) == 27
    for k in stacks:
        assert k.usable, [g.check for g in k.gates if g.stops_pipeline]


def test_axial_groups_match_the_scanners_own_stack_numbers_and_spacing(folder, measured):
    """Two header facts that ingest does not use here: StackID and SpacingBetweenSlices."""
    found = discover(folder / "dicom", folder / "unused")
    images = [i for f in found.files if not isinstance(i := read_image(f), str)]
    split = [s for s in group_series(images) if len(s.stacks) > 1]
    assert len(split) == 2
    differences = []
    for series in split:
        (path,) = {f.path for k in series.stacks for f in k.frames}
        ds = pydicom.dcmread(
            path,
            stop_before_pixels=True,
            specific_tags=["PerFrameFunctionalGroupsSequence", "SharedFunctionalGroupsSequence"],
        )
        for k in series.stacks:
            assert len({f.stack_id for f in k.frames}) == 1
            for f in k.frames:
                item = ds.PerFrameFunctionalGroupsSequence[f.index].get("PixelMeasuresSequence")
                item = item or ds.SharedFunctionalGroupsSequence[0].PixelMeasuresSequence
                stated = float(item[0].SpacingBetweenSlices)
                differences.append(abs(slice_spacing(k) - stated))
        assert len({k.frames[0].stack_id for k in series.stacks}) == len(series.stacks)
    measured["axial_spacing_against_header_max_mm"] = max(differences)
    assert max(differences) < 1e-3


def _agreement_at(axial, sagittal, shift_mm):
    """Correlation of the axial voxels with the sagittal volume sampled at the same places."""
    grid = np.indices(axial.shape)[:, ::6, ::6, :].reshape(3, -1).T
    where = sagittal.patient_to_index(axial.index_to_patient(grid) + shift_mm)
    inside = np.all((where >= 0) & (where <= np.array(sagittal.shape) - 1), axis=1)
    a = axial.data[tuple(grid[inside].T)]
    b = map_coordinates(sagittal.data.astype(np.float32), where[inside].T, order=1)
    return linear_agreement(a, b), int(inside.sum())


def test_axial_stacks_sit_where_the_sagittal_images_show_the_same_tissue(ingested, measured):
    """dcm2niix refuses these series, so the check is the anatomy itself.

    Each T2 axial stack is compared with the T2 sagittal volume through patient coordinates.
    Agreement must be better at zero shift than at 12 mm along any patient axis, and best within
    3 mm of zero when the stack is moved front to back and head to foot.
    """
    out, study = ingested
    sagittal = load_nifti(out / find(study, "sagittal", "T2").stacks[0].volume_file)
    rows = []
    for k in find(study, "axial", "T2").stacks:
        axial = load_nifti(out / k.volume_file)
        centre, n = _agreement_at(axial, sagittal, np.zeros(3))
        moved = [
            _agreement_at(axial, sagittal, sign * 12.0 * axis)[0]
            for axis in np.eye(3)
            for sign in (-1, 1)
        ]
        shifts = np.arange(-10.0, 10.5, 0.5)
        best = {
            name: float(
                shifts[np.argmax([_agreement_at(axial, sagittal, s * axis)[0] for s in shifts])]
            )
            for name, axis in (("front_back", np.eye(3)[1]), ("head_foot", np.eye(3)[2]))
        }
        rows.append(
            {
                "correlation": centre,
                "best_when_shifted_12_mm": max(moved),
                "best_shift_mm": best,
                "n_points": n,
            }
        )
    measured["axial_T2_against_sagittal_T2"] = rows
    for row in rows:
        assert row["correlation"] > row["best_when_shifted_12_mm"]
        assert max(abs(s) for s in row["best_shift_mm"].values()) <= 3.0


def test_triage(ingested, measured):
    _, study = ingested
    t = triage(study)
    series, stack = study.stack(t.primary)
    measured["triage"] = {
        "primary": [stack.orientation, series.sequence],
        "tier": t.best_possible_tier.value,
        "reason": t.reason,
        "scores": {
            f"{study.stack(c.stack_id)[1].orientation} {study.stack(c.stack_id)[0].sequence} "
            f"{c.stack_id}": [c.role, c.score]
            for c in t.candidates
        },
    }
    assert t.best_possible_tier is Tier.B
    assert (stack.orientation, series.sequence) == ("sagittal", "T2")
    assert len(t.fusion) == 13  # the other 3 whole series and 10 angled axial stacks
