"""Three thick series of one phantom: what a second series adds, and when it is refused."""

import numpy as np
import pytest
from series_phantom import BUMPS, CENTRE, coarse, image, inside, labels, moved

from trasluz.core.gates import Outcome
from trasluz.core.structures import Structure, StructureTable
from trasluz.fuse.companions import Companion, check_agreement, choose_companions, side_views
from trasluz.fuse.register import register
from trasluz.fuse.view import side_view
from trasluz.ingest.records import SeriesRecord, StackRecord, StudyRecord
from trasluz.prepare import check_measured_slices, filled_grid, interpolate_labels
from trasluz.triage import TriageRecord

MODEL = 1.5
MOTION = moved([1.2, -0.8, 1.5], degrees=1.5)


def wrong_mm3(volume) -> float:
    """Volume where the filled map and the phantom's formula differ."""
    ijk = np.stack(np.meshgrid(*map(np.arange, volume.shape), indexing="ij"), -1)
    truth = inside(volume.index_to_patient(ijk.reshape(-1, 3))).reshape(volume.shape)
    return float(np.count_nonzero(truth != (volume.data > 0)) * volume.voxel_volume_mm3)


def table() -> StructureTable:
    names = {"clinical_name": "x", "name_en": "x", "name_es": "x", "model": "x"}
    return StructureTable(structures=[Structure(label=1, key="solid", **names)])


# -- registration --------------------------------------------------------------


@pytest.mark.parametrize("plane", ["cor", "ax"])
def test_a_movement_between_series_is_found(plane):
    first = image("sag", noise=4, seed=1)
    second = image(plane, noise=4, seed=2, motion=MOTION)
    got = register(first, second, labels("sag").data > 0)
    assert got.accepted
    # A point of the first series lies in the second where the inverse movement puts it.
    points = CENTRE + np.random.default_rng(0).uniform(-12, 12, (200, 3))
    to = np.linalg.inv(MOTION)
    true = points @ to[:3, :3].T + to[:3, 3]
    found = points @ got.matrix[:3, :3].T + got.matrix[:3, 3]
    before = np.linalg.norm(points - true, axis=1).mean()
    after = np.linalg.norm(found - true, axis=1).mean()
    assert before > 2.0
    assert after < 0.35


def test_images_of_something_else_are_refused():
    first = image("sag", noise=4, seed=1)
    noise = np.random.default_rng(3).normal(100, 20, image("ax").shape)
    got = register(first, image("ax").with_data(noise.astype(np.float32)), labels("sag").data > 0)
    assert not got.accepted
    assert got.reason in ("halves_disagree", "moved_too_far")


def test_registration_repeats():
    first, second = image("sag", noise=4, seed=1), image("ax", noise=4, seed=2, motion=MOTION)
    a, b = (register(first, second, labels("sag").data > 0) for _ in range(2))
    assert np.array_equal(a.matrix, b.matrix)


# -- the view of a second series, and what it adds -------------------------------


def test_a_side_view_lies_where_the_solid_is():
    grid = filled_grid(labels("sag"), 1.0)
    view = side_view(labels("ax", motion=MOTION), None, np.linalg.inv(MOTION), grid)
    seen = view.weight.data > 0
    ijk = np.argwhere(seen)
    truth = inside(grid.index_to_patient(ijk))
    assert np.mean(truth != (view.labels.data[seen] > 0)) < 0.01
    assert view.weight.data.max() <= 1 and view.weight.data.min() >= 0


def test_other_series_make_the_shape_between_the_slices_truer():
    own = labels("sag")
    grid = filled_grid(own, 1.0)
    views = [side_view(labels(p), None, np.eye(4), grid) for p in ("cor", "ax")]
    alone = interpolate_labels(own, target_spacing_mm=1.0)
    both = interpolate_labels(own, target_spacing_mm=1.0, others=views)
    assert both.record.structures[0].other_series
    assert wrong_mm3(both.volume) < 0.85 * wrong_mm3(alone.volume)
    # The measured slices are not theirs to change.
    assert check_measured_slices(own, both).outcome is Outcome.PASS


def test_a_series_that_predicts_the_hidden_slices_worse_is_not_used():
    own = labels("sag")
    grid = filled_grid(own, 1.0)
    view = side_view(labels("ax"), None, np.eye(4), grid)
    # It says the solid is missing on every other slice, where the first series shows it.
    n = grid.shape[2] // own.shape[2]
    holes = view.labels.data * (np.arange(grid.shape[2]) // n % 2)
    bad = type(view)(view.labels.with_data(holes.astype(np.uint8)), view.outline, view.weight)
    alone = interpolate_labels(own, target_spacing_mm=1.0)
    got = interpolate_labels(own, target_spacing_mm=1.0, others=[bad])
    assert not got.record.structures[0].other_series
    assert np.array_equal(got.volume.data, alone.volume.data)


def test_a_view_on_another_grid_is_refused():
    view = side_view(labels("ax"), None, np.eye(4), filled_grid(labels("cor"), 1.0))
    with pytest.raises(ValueError, match="not on the grid"):
        interpolate_labels(labels("sag"), target_spacing_mm=1.0, others=[view])


# -- the stage -------------------------------------------------------------------


def companion(plane="ax", **how) -> Companion:
    seen = image(plane, noise=4, seed=2, motion=how.get("motion"))
    return Companion("s02-1", seen, coarse(labels(plane, **how), MODEL))


def test_the_stage_registers_compares_and_offers():
    first, own = image("sag", noise=4, seed=1), labels("sag")
    views, record = side_views(first, own, [companion(motion=MOTION)], 1.0, MODEL)
    (series,), (row,) = record.series, record.structures
    assert series.used and series.reason == "ok"
    assert series.shift_mm == pytest.approx(np.linalg.norm(MOTION[:3, 3] - (CENTRE - MOTION[:3, :3] @ CENTRE)), abs=0.5)
    assert row.offered and row.apart_mm < 0.6
    assert len(views) == 1
    (gate,) = check_agreement(record, table())
    assert gate.outcome is Outcome.PASS and gate.values["differs"] is False


def test_two_series_that_draw_a_structure_differently_are_recorded_and_not_combined():
    first, own = image("sag", noise=4, seed=1), labels("sag")
    c = companion()
    thinner = labels("ax", bumps=())
    # The second series' labels stop halfway: a third of the solid is missing.
    thinner.data[:, : thinner.shape[1] // 2, :] = 0
    views, record = side_views(first, own, [Companion("s02-1", c.image, thinner)], 1.0, MODEL)
    (row,) = record.structures
    assert not row.offered
    assert not (views[0].labels.data > 0).any()
    (gate,) = check_agreement(record, table())
    assert gate.values["differs"] is True
    assert gate.outcome is Outcome.PASS  # it does not lower the state
    assert gate.structure == "solid"


# -- which series ------------------------------------------------------------------


def _stack(name, plane, n=20, usable=True, size=(0.6, 0.6, 4.5)):
    turn = {"sag": [1, 2, 0], "cor": [0, 2, 1], "ax": [0, 1, 2]}[plane]
    affine = np.eye(4)
    affine[:3, :3] = np.eye(3)[:, turn] * size
    return StackRecord(
        stack_id=name,
        usable=usable,
        n_slices=n,
        shape=(100, 100, n),
        voxel_size_mm=size,
        slice_axis=2,
        affine_lps=affine.tolist(),
        volume_file=f"{name}.nii.gz",
    )


def _study(*rows) -> StudyRecord:
    series = [
        SeriesRecord(
            series_id=k.stack_id[:3],
            source="dicom",
            modality="MR",
            n_files=1,
            n_frames=1,
            encoding="classic",
            sha256="0",
            sequence=q,
            stacks=[k],
        )
        for k, q in rows
    ]
    return StudyRecord(pipeline_version="0", readers={}, n_files_seen=1, series=series)


def test_one_series_per_other_plane_the_same_contrast_first():
    study = _study(
        (_stack("s01-1", "sag"), "T2"),
        (_stack("s02-1", "sag"), "T1"),
        (_stack("s03-1", "ax"), "T1"),
        (_stack("s04-1", "ax"), "T2"),
        (_stack("s05-1", "cor", n=5), "T2"),
        (_stack("s06-1", "cor", usable=False), "T2"),
        (_stack("s07-1", "cor"), "T1"),
    )
    names = [f"s0{n}-1" for n in range(2, 8)]
    choice = TriageRecord(primary="s01-1", fusion=names, reason="-", candidates=[])
    assert choose_companions(study, choice, "s01-1") == ["s04-1", "s07-1"]
    assert choose_companions(study, choice, "s02-1") == []


def test_the_bumps_lie_between_the_sagittal_slices():
    """The phantom's premise: the first series does not show how far they go."""
    for middle, _ in BUMPS:
        x = (CENTRE[0] + middle[0] - labels("sag").index_to_patient([0, 0, 0])[0]) / 4.5
        assert abs(x - round(x)) == pytest.approx(0.5, abs=1e-6)
