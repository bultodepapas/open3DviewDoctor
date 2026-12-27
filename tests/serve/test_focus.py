"""What an exam of the spine shows first. Invented sizes; the rules are those of focus.py."""

import pytest

from trasluz.serve.focus import around_the_spine, is_spine_exam

RUN = {"stack_id": "s02-1", "making": {"stages": [{"name": "segment", "settings": {}}]}}
WITH_MODEL = {
    "stack_id": "s02-1",
    "making": {"stages": [{"name": "segment", "settings": {"spine_model": "a model"}}]},
}


def exam(**primary):
    other = {"spine": True, "body_part": "spine_low", "stacks": [{"stack_id": "s01-1"}]}
    return {"series": [other, {"stacks": [{"stack_id": "s02-1"}], **primary}]}


@pytest.mark.parametrize(
    ("primary", "run", "spine"),
    [
        ({"body_part": "spine_low"}, RUN, True),
        ({"body_part": "sacrum"}, RUN, True),
        ({"spine": True}, RUN, True),
        ({"body_part": None}, WITH_MODEL, True),
        ({"body_part": None}, RUN, False),  # another series says spine, not the primary one
        ({"body_part": "abdomen"}, WITH_MODEL, False),
        ({}, {}, False),
    ],
)
def test_the_primary_series_says_what_the_exam_is_of(primary, run, spine):
    assert is_spine_exam(exam(**primary), run) is spine


def structure(key, size=30.0, edge=False):
    return {"key": key, "volume_mm3": size, "touches_scan_edge": edge}


def test_everything_that_is_not_the_spine_is_around_it():
    keys = ("vertebrae_L1", "intervertebral_disc_L1_L2", "sacrum", "spinal_canal", "spinal_cord")
    beside = ("hip_left", "iliopsoas_right", "aorta", "colon")
    assert around_the_spine([structure(k) for k in (*keys, *beside)]) == list(beside)


def test_a_vertebra_that_is_mostly_outside_the_scan_goes_with_them():
    lumbar = [structure(f"vertebrae_L{n}", 30.0 + n, edge=True) for n in range(1, 6)]
    sliver, small = structure("vertebrae_T11", 9.0, edge=True), structure("vertebrae_T12", 9.0)
    assert around_the_spine([sliver, small, *lumbar]) == ["vertebrae_T11"]


def test_without_a_spine_nothing_is_faint():
    assert around_the_spine([structure("liver"), structure("aorta")]) == []
