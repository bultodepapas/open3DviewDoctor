"""Which reach suits a structure: hide measured slices, predict them, compare.

The reach is how far a distance to an outline counts between two slices, in slice intervals. A
short one keeps every outline to itself; a long one lets a surface that runs sideways from slice
to slice be drawn as a slope instead of a step. Which is better depends on the shape.

Every slice of the scan that has a neighbour on both sides is predicted from the slices one and
three steps away, as if every second slice had not been taken, by the same rule that fills the
real gaps. The prediction is compared with the outline that was measured there. Nothing from
outside the study is used, and no opinion.

The hidden gaps are twice as wide as the real ones, so the error is larger than the one between
the real slices. It compares two reaches on one structure. It is not the accuracy of the model.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from .records import HoldOut

#: The reach used unless another predicts better. Chosen on public data, see the module
#: ``interpolate``.
USUAL_REACH = 0.5
REACHES = (USUAL_REACH, 0.75, 1.0)
#: Outlines a structure needs before the test is believed.
MIN_OUTLINES = 5
#: Another reach must predict better by this share of the usual one's error. Chosen on public data:
#: a smaller margin changes more structures and gains nothing that can be told from noise.
MARGIN = 0.05

#: Catmull-Rom weights halfway between the middle two of four slices.
_HALFWAY = (-1 / 16, 9 / 16, 9 / 16, -1 / 16)


def choice_settings() -> dict[str, float | int | list[float]]:
    """How the reach is chosen, for the record of a run."""
    return {
        "usual_reach_intervals": USUAL_REACH,
        "reaches_tested_intervals": list(REACHES),
        "min_outlines_for_the_test": MIN_OUTLINES,
        "margin_for_another_reach": MARGIN,
    }


def outline_length_mm(section: np.ndarray, pitch: tuple[float, float]) -> float:
    """Length of the outline of a slice, corrected for the steps of the pixels."""
    padded = np.pad(section, 1).astype(np.int8)
    rows = np.count_nonzero(np.diff(padded, axis=0)) * pitch[1]
    cols = np.count_nonzero(np.diff(padded, axis=1)) * pitch[0]
    # A smooth closed curve crosses the lines of a grid 4 / pi times its length.
    return float(rows + cols) * np.pi / 4


def compare_reaches(
    present: np.ndarray,
    outline: Callable[[int], np.ndarray],
    distance: Callable[[int], np.ndarray],
    pitch: tuple[float, float],
    interval_mm: float,
    aside: Callable[[int, tuple[int, ...], float], np.ndarray] | None = None,
) -> HoldOut:
    """The test for one structure.

    ``present`` says which slices hold it, ``outline(k)`` is its mask on slice ``k`` and
    ``distance(k)`` the signed distance to its outline there, exact up to twice the largest
    reach. Slices are asked for in rising order, at most three steps back. ``aside(k, far, limit)``
    is what other series add on slice ``k`` to a prediction from the slices ``far``.
    """
    outlines, last = int(present.sum()), len(present) - 1
    hidden = [k for k in range(1, last) if present[k - 1 : k + 2].any()]
    if outlines < MIN_OUTLINES or not hidden:
        return HoldOut(result="too_few_slices", hidden_slices=len(hidden), error_mm={})
    wrong, length = np.zeros(len(REACHES)), 0.0
    wrong_aside = np.zeros(len(REACHES))
    for k in hidden:
        # Past the end of the scan the pipeline repeats the last slice; so does the test.
        far = (k - 3 if k >= 3 else k - 1, k - 1, k + 1, k + 3 if k + 3 <= last else k + 1)
        around, truth = [distance(q) for q in far], outline(k)
        for n, reach in enumerate(REACHES):
            limit = reach * 2 * interval_mm
            guess = sum(
                w * np.clip(f, -limit, limit) for w, f in zip(_HALFWAY, around, strict=True)
            )
            wrong[n] += np.count_nonzero((guess > 0) != truth)
            if aside is not None:
                wrong_aside[n] += np.count_nonzero((guess + aside(k, far, limit) > 0) != truth)
        length += outline_length_mm(truth, pitch)
    error = wrong * pitch[0] * pitch[1] / length
    best = int(error.argmin())  # the shortest reach wins a tie
    better = error[best] < (1 - MARGIN) * error[0]
    with_others = wrong_aside[best if better else 0] * pitch[0] * pitch[1] / length
    return HoldOut(
        result="other_reach_predicts_better" if better else "usual_reach_kept",
        hidden_slices=len(hidden),
        error_mm={f"{r:g}": float(e) for r, e in zip(REACHES, error, strict=True)},
        other_series_error_mm=None if aside is None else float(with_others),
    )


def other_series_help(test: HoldOut) -> bool:
    """Do the other series predict the hidden slices better, by the same margin as a reach must?"""
    if test.other_series_error_mm is None or not test.error_mm:
        return False
    alone = test.error_mm[f"{chosen_reach(test):g}"]
    return test.other_series_error_mm < (1 - MARGIN) * alone


def chosen_reach(test: HoldOut) -> float:
    if test.result != "other_reach_predicts_better":
        return USUAL_REACH
    return float(min(test.error_mm, key=lambda r: (test.error_mm[r], float(r))))
