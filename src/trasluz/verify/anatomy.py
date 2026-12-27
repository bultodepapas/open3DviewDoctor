"""Gate 3: anatomical rules, one structure at a time.

Every check here is soft: it lowers what is claimed about a structure and says why.
A structure that reaches the edge of the scan is cut off. It is shown as partial, in
the state "check with care" (decision 21 in docs/decisions.md); :func:`cut_off_structures`
lists these so that exports and text can say "continues beyond the scan".

The messages describe the label map, never the person.
"""

from __future__ import annotations

import json
import re
from functools import cache
from importlib import resources
from itertools import pairwise

import numpy as np
from scipy import ndimage

from trasluz.core.gates import GateResult, Outcome, derive_state
from trasluz.core.hashing import sha256_bytes
from trasluz.core.structures import State, Structure, StructureTable
from trasluz.core.volume import Volume

from ._labels import Labelled, is_cut, measure, outer_faces, pairs

EDGE_CHECK = "touches_scan_edge"

#: General limits. They are starting values; ``resources/reference_ranges.json`` holds other
#: ones for structures where reference masks do not meet them (two-lobed or midline ones).
MIN_LARGEST_SHARE = 0.90
MAX_WRONG_SIDE_SHARE = 0.05
PAIR_MARGIN_MM = 5.0
MAX_LEVEL_GAP_RATIO = 1.6
MIN_VOXELS = 10
#: A structure that ends this close to the edge may continue outside: the segmentation
#: models work on voxels of 1.5 mm and are least certain in the outermost ones.
EDGE_NEAR_MM = 1.5

#: Classes that hold several separate parts by definition.
SEVERAL_PARTS = frozenset({"vertebrae", "intervertebral_discs", "costal_cartilages", "pulmonary_vein"})

LEVELS = (
    [f"C{i}" for i in range(1, 8)]
    + [f"T{i}" for i in range(1, 13)]
    + [f"L{i}" for i in range(1, 6)]
    + ["S1"]
)


@cache
def reference_ranges() -> dict:
    """Limits per structure, measured on public reference masks. The file states how.

    They serve to find faulty labels. They are not ranges of healthy anatomy.
    """
    path = resources.files("trasluz.verify").joinpath("resources/reference_ranges.json")
    return json.loads(path.read_text("utf-8"))


def limits() -> dict[str, float | int | str]:
    """The general limits, and which table holds those per structure, for the record of a run."""
    table = json.dumps(reference_ranges(), sort_keys=True).encode()
    return {
        "min_largest_share": MIN_LARGEST_SHARE,
        "max_wrong_side_share": MAX_WRONG_SIDE_SHARE,
        "pair_margin_mm": PAIR_MARGIN_MM,
        "max_level_gap_ratio": MAX_LEVEL_GAP_RATIO,
        "min_voxels": MIN_VOXELS,
        "edge_near_mm": EDGE_NEAR_MM,
        "reference_ranges_sha256": sha256_bytes(table),
    }


def _limit(key: str, name: str, general: float | None = None) -> float | None:
    return reference_ranges()["structures"].get(key, {}).get(name, general)


def _result(check: str, outcome: Outcome, key: str | None, message: str, **values) -> GateResult:
    return GateResult(
        gate=3, check=check, kind="soft", outcome=outcome, structure=key, message=message, values=values
    )


# -- one structure --------------------------------------------------------


def _face_name(volume: Volume, axis: int, end: int) -> str:
    """The patient direction a face of the grid looks towards."""
    out = volume.direction[:, axis] * (1 if end else -1)
    k = int(np.argmax(np.abs(out)))
    return (("right", "left"), ("front", "back"), ("feet", "head"))[k][int(out[k] > 0)]


def _edge(volume: Volume, item: Labelled) -> GateResult:
    faces = outer_faces(volume, item)
    names = sorted({_face_name(volume, a, e) for a, e in faces})
    gaps = [
        gap * volume.spacing[axis]
        for axis, s in enumerate(item.box)
        for gap in (s.start, volume.shape[axis] - s.stop)
    ]
    if faces or item.at_padding:
        return _result(
            EDGE_CHECK,
            Outcome.FAIL,
            item.key,
            "The structure continues beyond the scan, so only part of it is labelled."
            if faces
            else "The structure ends where the image data ends, so only part of it may be labelled.",
            touches=True,
            faces=names,
            at_padding=item.at_padding,
            distance_to_edge_mm=0.0 if faces else round(min(gaps), 2),
        )
    near = min(gaps) <= EDGE_NEAR_MM
    return _result(
        EDGE_CHECK,
        Outcome.WARN if near else Outcome.PASS,
        item.key,
        "The structure ends so close to the edge of the scan that part of it may be outside the images."
        if near
        else "The structure lies inside the scan.",
        touches=False,
        faces=[],
        distance_to_edge_mm=round(min(gaps), 2),
    )


def _components(volume: Volume, item: Labelled) -> GateResult:
    # Voxels that share a face, an edge or a corner belong together: with thick slices a thin
    # slanted structure is connected by corners only.
    labels, n = ndimage.label(item.mask, structure=np.ones((3, 3, 3)))
    sizes = np.bincount(labels.ravel())[1:]
    share = float(sizes.max() / sizes.sum())
    values = {
        "components": int(n),
        "largest_share": round(share, 4),
        "outside_largest_mm3": round(float((sizes.sum() - sizes.max()) * volume.voxel_volume_mm3), 1),
    }
    if item.key in SEVERAL_PARTS:
        return _result(
            "connected_components",
            Outcome.NOT_RUN,
            item.key,
            "This label covers several separate parts, so their number is reported and not judged.",
            **values,
        )
    limit = _limit(item.key, "min_largest_share", MIN_LARGEST_SHARE)
    ok = share >= limit
    return _result(
        "connected_components",
        Outcome.PASS if ok else Outcome.WARN,
        item.key,
        "The computer's outline is in one part, or nearly so."
        if ok
        else "The computer's outline is in several separate parts.",
        **values,
        min_largest_share=limit,
    )


def _minimum_volume(volume: Volume, item: Labelled, cut_off: bool) -> GateResult:
    mm3 = item.n_voxels * volume.voxel_volume_mm3
    values = {"volume_mm3": round(mm3, 1), "voxels": item.n_voxels}
    if item.n_voxels < MIN_VOXELS:
        return _result(
            "minimum_volume",
            Outcome.WARN,
            item.key,
            "Only a few voxels carry this label.",
            **values,
            min_voxels=MIN_VOXELS,
        )
    limit = _limit(item.key, "min_volume_mm3")
    if cut_off or limit is None:
        reason = "it is cut off by the scan" if cut_off else "there is no reference size for it"
        return _result(
            "minimum_volume",
            Outcome.NOT_RUN,
            item.key,
            f"The completeness of this outline was not checked: {reason}.",
            **values,
        )
    ok = mm3 >= limit
    return _result(
        "minimum_volume",
        Outcome.PASS if ok else Outcome.WARN,
        item.key,
        "The automatic check of completeness gave no warning."
        if ok
        else "The computer's outline may be incomplete.",
        **values,
        limit_mm3=limit,
    )


def _intensity(image: Volume, item: Labelled) -> GateResult:
    low, high = _limit(item.key, "hu_low"), _limit(item.key, "hu_high")
    if low is None or high is None:
        return _result(
            "ct_intensity",
            Outcome.NOT_RUN,
            item.key,
            "There is no reference intensity for this structure.",
        )
    median = float(np.median(np.asarray(image.data[item.box])[item.mask]))
    ok = low <= median <= high
    return _result(
        "ct_intensity",
        Outcome.PASS if ok else Outcome.WARN,
        item.key,
        "The automatic check of image values gave no warning."
        if ok
        else "The computer's outline may include neighbouring parts.",
        median_hu=round(median, 1),
        low_hu=low,
        high_hu=high,
    )


# -- left and right -------------------------------------------------------


def _pair_checks(volume: Volume, found: dict[str, Labelled]) -> list[GateResult]:
    out = []
    for left, right in pairs(found):
        axis = left.centroid - right.centroid
        distance = float(axis[0])
        # Share of each member beyond the plane half way between the two centres.
        middle = (left.centroid + right.centroid) / 2
        pl, pr = (left.points(volume) - middle) @ axis, (right.points(volume) - middle) @ axis
        share = {left.key: float((pl < 0).mean()), right.key: float((pr > 0).mean())}
        for item in (left, right):
            wrong_order = distance < PAIR_MARGIN_MM
            mixed = share[item.key] > _limit(item.key, "max_share_beyond_middle", MAX_WRONG_SIDE_SHARE)
            if wrong_order:
                message = "The left and right outlines of this pair are not clearly on their own sides."
            elif mixed:
                message = "Part of the computer's outline may be on the wrong side."
            else:
                message = "The left and right outlines of this pair are on the expected sides."
            out.append(
                _result(
                    "paired_side",
                    Outcome.FAIL if distance <= -PAIR_MARGIN_MM
                    else Outcome.WARN if wrong_order or mixed
                    else Outcome.PASS,
                    item.key,
                    message,
                    left_minus_right_mm=round(distance, 1),
                    share_beyond_middle=round(share[item.key], 4),
                )
            )
    paired = {i.key for pair in pairs(found) for i in pair}
    for key, item in found.items():
        if item.structure.side and key not in paired:
            out.append(
                _result(
                    "paired_side",
                    Outcome.NOT_RUN,
                    key,
                    "Only one side of this pair was labelled, so the sides cannot be compared.",
                )
            )
    return out


# -- sequences: vertebrae and ribs ----------------------------------------


def _back_end(volume: Volume, item: Labelled) -> np.ndarray:
    """Centre of the rearmost tenth of a structure.

    Ribs slope down from the spine by different amounts, so their centres do not keep the
    order of the ribs: a short twelfth can be centred above a long eleventh. Of four
    definitions tried on the reference masks (182 rows of uncut ribs) this one raised the
    fewest false alarms: 4 for order and 6 for spacing, against 13 and 7 for the centre.
    """
    points = item.points(volume)
    return points[points[:, 1] >= np.quantile(points[:, 1], 0.90)].mean(axis=0)


def _sequence(
    check: str,
    what: str,
    levels: list[str],
    items: dict[str, Labelled],
    where: dict[str, np.ndarray],
) -> list[GateResult]:
    """Order along the body, skipped levels, and distances between neighbours.

    ``items`` maps a level name to its label. ``where`` gives the point that stands for a
    level, and leaves out levels the scan cuts off: a fragment has no usable position.
    Results: one for the whole row, then one per structure in it.
    """
    present = [lv for lv in levels if lv in items]
    placed = [lv for lv in present if lv in where]
    between = levels[levels.index(present[0]) : levels.index(present[-1]) + 1]
    skipped = [lv for lv in between if lv not in items]
    reversed_at = [b for a, b in pairwise(placed) if where[b][2] >= where[a][2]]

    steps = {
        b: float(np.linalg.norm(where[a] - where[b]))
        for a, b in pairwise(placed)
        if levels.index(b) == levels.index(a) + 1
    }
    # Compare a step with its neighbours only: the distance grows steadily down the spine.
    order = list(steps)
    wide = []
    for i, lv in enumerate(order):
        near = [steps[order[j]] for j in range(max(0, i - 2), min(len(order), i + 3)) if j != i]
        if len(near) >= 2 and steps[lv] > MAX_LEVEL_GAP_RATIO * float(np.median(near)):
            wide.append(lv)

    problems = {}
    for lv in reversed_at:
        problems[lv] = "The computer's names for the levels are not in order here."
    for lv in wide:
        problems.setdefault(lv, "The computer may have skipped a level when naming them.")
    for lv in skipped:
        # The labels on both sides of a missing level may be off by one.
        i = levels.index(lv)
        for neighbour in (
            next((x for x in reversed(levels[:i]) if x in items), None),
            next((x for x in levels[i + 1 :] if x in items), None),
        ):
            if neighbour:
                problems.setdefault(neighbour, "The level next to this one was not named by the computer.")
    ok = not problems
    message = (
        f"The computer named every {what} level in order."
        if ok
        else f"The computer could not name every {what} level in order. The names may be wrong."
    )
    out = [
        _result(
            check,
            Outcome.PASS if ok else Outcome.WARN,
            None,
            message,
            count=len(present),
            first=present[0],
            last=present[-1],
            skipped=skipped,
            out_of_order=reversed_at,
            wide_gap_above=wide,
            cut_off_not_placed=[lv for lv in present if lv not in where],
            step_mm=[round(s, 1) for s in steps.values()],
        )
    ]
    for lv in present:
        out.append(
            _result(
                check,
                Outcome.WARN if lv in problems else Outcome.PASS,
                items[lv].key,
                f"{problems[lv]} This name may be wrong."
                if lv in problems
                else "The name of this level is in its place in the row.",
                level=lv,
            )
        )
    return out


def _vertebrae(volume: Volume, found: dict[str, Labelled]) -> list[GateResult]:
    items = {k.removeprefix("vertebrae_"): v for k, v in found.items() if k.startswith("vertebrae_")}
    items = {k: v for k, v in items.items() if k in LEVELS}
    if len(items) >= 2:
        where = {k: v.centroid for k, v in items.items() if not is_cut(volume, v)}
        return _sequence("vertebra_sequence", "vertebra", LEVELS, items, where)
    reason = (
        "This model gives all vertebrae one label, so their levels cannot be checked."
        if "vertebrae" in found
        else "The computer named fewer than two vertebra levels, so their order was not checked."
    )
    return [_result("vertebra_sequence", Outcome.NOT_RUN, None, reason, count=len(items))]


def _ribs(volume: Volume, found: dict[str, Labelled]) -> list[GateResult]:
    out = []
    for side in ("left", "right"):
        items = {m[1]: v for k, v in found.items() if (m := re.fullmatch(rf"rib_{side}_(\d+)", k))}
        if len(items) >= 2:
            levels = [str(i) for i in range(1, 13)]
            where = {k: _back_end(volume, v) for k, v in items.items() if not is_cut(volume, v)}
            out += _sequence(f"rib_sequence_{side}", f"{side} rib", levels, items, where)
    return out


# -- the gate -------------------------------------------------------------


def check_anatomy(
    label_map: Volume, table: StructureTable, image: Volume | None = None, modality: str | None = None
) -> list[GateResult]:
    """Run gate 3. ``structure`` is None for the results that cover a whole row of levels.

    ``image`` lies on the grid of the label map. Intensities are checked only with it and only
    for ``modality == "CT"``: MR intensities have no fixed scale. The result is then NOT_RUN.
    """
    if image is not None and not image.same_grid(label_map):
        raise ValueError("the image and the label map are not on the same grid")
    found = measure(label_map, table, image)
    out: list[GateResult] = []
    for item in found.values():
        edge = _edge(label_map, item)
        out += [
            edge,
            _components(label_map, item),
            _minimum_volume(label_map, item, cut_off=edge.outcome == Outcome.FAIL),
        ]
        if modality == "CT" and image is not None:
            out.append(_intensity(image, item))
        else:
            message = "The images are not known to be CT, so their values under this label were not checked."
            out.append(_result("ct_intensity", Outcome.NOT_RUN, item.key, message))
    out += _pair_checks(label_map, found)
    out += _vertebrae(label_map, found) + _ribs(label_map, found)
    return out


def cut_off_structures(results: list[GateResult]) -> set[str]:
    """Keys of the structures the scan cuts off. They must not be shown as whole."""
    return {
        r.structure
        for r in results
        if r.check == EDGE_CHECK and r.outcome == Outcome.FAIL and r.structure
    }


#: Structures a gate 2 check is about, although they are not paired.
_ABOUT = {
    "heart_tip": {"heart"},
    "liver_spleen_size": {"liver", "spleen"},
    "organ_sides": {"liver", "spleen"},
    "vessel_sides": {"aorta", "inferior_vena_cava"},
}


#: Study-level warnings whose whole content is a lower tier. They do not also lower the state.
_STATED_BY_TIER = frozenset({"slices_contiguous"})


def study_warnings_by_structure(
    study_level: list[GateResult], structures: list[Structure]
) -> list[GateResult]:
    """Each warning about the study, repeated for every structure it casts doubt on.

    Without this a study-level warning would lower nothing. Gate 3 reports on each structure
    itself, so only gates 1 and 2 are carried over.
    """
    out = []
    for g in study_level:
        soft_failure = g.outcome == Outcome.FAIL and not g.stops_pipeline
        if g.structure is not None or not (g.outcome == Outcome.WARN or soft_failure):
            continue
        # Gaps between slices are a property of the scan, stated by tier B: "measured, with gaps
        # filled in". Repeating that as a state would make every routine thick-slice study read
        # "check with care" throughout, and the state would tell the reader nothing (decision 26).
        if g.check in _STATED_BY_TIER:
            continue
        for s in structures:
            # Any other gate 1 warning covers every voxel, so every structure.
            covered = g.gate == 1
            if g.gate == 2:  # left and right: the paired structures, and those the check compares
                covered = s.side is not None or s.key in _ABOUT.get(g.check, ())
            if covered:
                out.append(g.model_copy(update={"structure": s.key}))
    return out


def structure_state(results: list[GateResult], key: str) -> State:
    """State of one structure from all gate results of a study.

    A failure that covers the whole study counts against every structure. A structure cut
    off by the scan asks for care: it is shown as partial, never as whole (decision 21).
    """
    own = [r for r in results if r.structure == key or (r.structure is None and r.stops_pipeline)]
    return derive_state(own)


__all__ = [
    "check_anatomy",
    "cut_off_structures",
    "reference_ranges",
    "structure_state",
    "study_warnings_by_structure",
]
