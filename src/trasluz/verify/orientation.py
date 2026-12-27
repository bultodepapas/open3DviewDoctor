"""Gate 2: does the anatomy lie on the side of the patient it should?

A conflict stops the pipeline and asks a person. Nothing is flipped here: people
with mirrored organs exist, and a flip would hide a real error.

Why there are five checks. A mirrored scan is one whose stored geometry has left and
right exchanged. Segmentation models name structures largely by the side of the image
they are on, so they do not simply carry the mirror into the label map. Measured in the lab
with TotalSegmentator 2.18.0 ``total`` on nine public CTs with a whole heart, each run as
stored and mirrored on purpose (eight of them belong to the model's own training
collection): on the mirrored scans the model exchanged every pair, and in eight of nine it
placed "liver" and "spleen" on their usual sides, because it called much of the real liver
"spleen". What stays mirrored is the shape. ``heart_tip`` stopped nine of nine mirrored
scans and none of the nine stored ones.

``heart_tip`` (hard) uses the shape of the heart: its longest axis points to the
patient's left. It is the check that exposes a mirrored scan. It needs a whole heart; a
heart the scan cuts off counts only together with the next check.

``liver_spleen_size`` (soft) notices that the "spleen" has become as large as the
"liver": it warned on eight of the nine mirrored scans. Organ sizes differ between people,
so it only warns.

``organ_sides`` and ``paired_sides`` (hard) compare the position of names with the side
they should be on. They expose labels and geometry that disagree with each other: an
axis flipped by a tool, a label map on the wrong affine, a wrong table. They pass on a
mirrored scan whose labels the model has exchanged.

``vessel_sides`` (soft) does the same with the aorta and the inferior vena cava, for
scans without upper-abdominal organs. The course of these vessels varies between people.

A scan without a whole heart therefore has no reliable protection against a mirrored
source here: see :func:`heart_confirms_sides`.
"""

from __future__ import annotations

import numpy as np

from trasluz.core.gates import GateResult, Outcome
from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume

from ._labels import Labelled, is_cut, measure, outer_faces, pairs

#: Distances smaller than this say nothing about side. Checked on the reference masks of
#: the public TotalSegmentator small dataset v2.0.1 (102 CTs, up to 97 with the organs in
#: question). Smallest distance found there: liver to spine 25 mm, liver to spleen 122 mm,
#: heart tip to heart centre 9 mm, aorta to inferior vena cava 17 mm.
ORGAN_MARGIN_MM = 10.0
HEART_MARGIN_MM = 5.0
#: Smallest liver-to-spleen volume ratio in the same masks: 3.2 (92 CTs, cut organs included).
MIN_LIVER_SPLEEN_RATIO = 2.0
PAIR_MARGIN_MM = 5.0
VESSEL_MARGIN_MM = 5.0

#: Below this volume a label may be a speck in the wrong place, not a structure.
MIN_EVIDENCE_MM3 = 1000.0


def limits() -> dict[str, float]:
    """The values above, for the record of a run."""
    return {
        "organ_margin_mm": ORGAN_MARGIN_MM,
        "heart_margin_mm": HEART_MARGIN_MM,
        "min_liver_spleen_ratio": MIN_LIVER_SPLEEN_RATIO,
        "pair_margin_mm": PAIR_MARGIN_MM,
        "vessel_margin_mm": VESSEL_MARGIN_MM,
        "min_evidence_mm3": MIN_EVIDENCE_MM3,
    }


_MIDLINE_PREFIXES = ("vertebrae", "sacrum", "spinal_cord", "intervertebral_discs")


def _lateral_axis(volume: Volume) -> int:
    """The grid axis that runs closest to the patient's left-right direction."""
    return int(np.argmax(np.abs(volume.direction[0])))


def _cut_at_the_side(volume: Volume, item: Labelled) -> bool:
    axis = _lateral_axis(volume)
    return any(a == axis for a, _ in outer_faces(volume, item))


def _midline_x(volume: Volume, found: dict[str, Labelled], near: Labelled) -> float | None:
    """x of the spine at the height of ``near``, or of the whole visible spine."""
    spine = [f.points(volume) for k, f in found.items() if k.startswith(_MIDLINE_PREFIXES)]
    if not spine:
        return None
    points = np.concatenate(spine)
    z = near.points(volume)[:, 2]
    level = points[(points[:, 2] >= z.min()) & (points[:, 2] <= z.max())]
    return float((level if len(level) else points)[:, 0].mean())


def heart_tip_offset(points: np.ndarray) -> float:
    """How far left of the heart's centre its tip lies, in mm.

    The tip is the front-lower end of the longest axis, a definition that does not use
    left or right. The heart's centre alone is a poor witness: in 3 of 90 reference masks
    it lay more than 10 mm to the right of the spine. The tip never lay right of the centre.
    """
    centred = points - points.mean(axis=0)
    _, vectors = np.linalg.eigh(np.cov(centred.T))
    axis = vectors[:, -1]
    if axis @ np.array([0.0, -1.0, -1.0]) < 0:
        axis = -axis
    along = centred @ axis
    return float(centred[along >= np.quantile(along, 0.98)][:, 0].mean())


def _usable(volume: Volume, found: dict[str, Labelled], key: str) -> Labelled | None:
    item = found.get(key)
    if item is None or item.n_voxels * volume.voxel_volume_mm3 < MIN_EVIDENCE_MM3:
        return None
    return item


def _heart_tip(volume: Volume, found: dict[str, Labelled]) -> GateResult:
    common = {"gate": 2, "check": "heart_tip", "kind": "hard"}
    heart = _usable(volume, found, "heart")
    if heart is None:
        return GateResult(
            **common,
            outcome=Outcome.NOT_RUN,
            message="The outline the shape check needs was not made, so mirrored images cannot be detected reliably from this result.",
            values={"detects_mirrored_scan": False},
        )
    distance = heart_tip_offset(heart.points(volume))
    # Cutting a heart turns its longest axis. In 84 reference masks cut on purpose, the tip
    # changed sides in none with the lower 75 % left, but in 7 with the lower 50 %.
    cut = is_cut(volume, heart)
    sizes_agree = _liver_spleen_size(volume, found).outcome == Outcome.WARN
    if distance >= HEART_MARGIN_MM:
        # A cut heart has a different longest axis, so it cannot confirm anything either.
        outcome = Outcome.WARN if cut else Outcome.PASS
        message = "The shape check of left and right agreed with the file."
    elif distance <= -HEART_MARGIN_MM and (not cut or sizes_agree):
        outcome = Outcome.FAIL
        message = (
            "The computer could not confirm which side of the images is left. "
            "No model is made until a person checks the orientation."
        )
    else:
        outcome = Outcome.WARN
        message = "The shape check could not settle which side of the images is left."
    if cut and outcome == Outcome.FAIL:
        message += " The outline this check uses is cut off by the scan, but a second check points the same way."
    elif cut:
        message += " The outline this check uses is cut off by the scan, so this is weak evidence."
    return GateResult(
        **common,
        outcome=outcome,
        message=message,
        values={
            "detects_mirrored_scan": not cut or outcome == Outcome.FAIL,
            "tip_left_of_centre_mm": round(distance, 1),
            "cut_by_the_scan": cut,
            "margin_mm": HEART_MARGIN_MM,
        },
    )


def _liver_spleen_size(volume: Volume, found: dict[str, Labelled]) -> GateResult:
    common = {"gate": 2, "check": "liver_spleen_size", "kind": "soft"}
    liver, spleen = _usable(volume, found, "liver"), _usable(volume, found, "spleen")
    if liver is None or spleen is None:
        return GateResult(
            **common, outcome=Outcome.NOT_RUN, message="The two outlines this check compares were not both made."
        )
    ratio = liver.n_voxels / spleen.n_voxels
    ok = ratio >= MIN_LIVER_SPLEEN_RATIO
    return GateResult(
        **common,
        outcome=Outcome.PASS if ok else Outcome.WARN,
        message="The automatic check for exchanged outlines gave no warning."
        if ok
        else "The outlines of two organs may have been exchanged, as happens on mirrored images. "
        "Check the orientation.",
        values={"liver_to_spleen_volume": round(ratio, 2), "min_ratio": MIN_LIVER_SPLEEN_RATIO},
    )


def _organ_sides(volume: Volume, found: dict[str, Labelled]) -> GateResult:
    common = {"gate": 2, "check": "organ_sides", "kind": "hard"}
    liver, spleen = _usable(volume, found, "liver"), _usable(volume, found, "spleen")
    # name -> (distance in mm, positive on the expected side; whether it may stop a study)
    evidence: dict[str, tuple[float, bool]] = {}
    if liver and spleen:
        d = float(spleen.centroid[0] - liver.centroid[0])
        whole = not (_cut_at_the_side(volume, liver) or _cut_at_the_side(volume, spleen))
        evidence["spleen_left_of_liver"] = (d, whole)
    for name, organ, sign in (("liver_right_of_spine", liver, -1), ("spleen_left_of_spine", spleen, 1)):
        midline = _midline_x(volume, found, organ) if organ else None
        if organ and midline is not None:
            # An organ cut at its side shows only part of itself, so its centre misleads.
            evidence[name] = (sign * float(organ.centroid[0] - midline), not _cut_at_the_side(volume, organ))
    if not evidence:
        return GateResult(
            **common,
            outcome=Outcome.NOT_RUN,
            message="The outlines this check needs were not usable, so it did not run.",
            values={"detects_mirrored_scan": False},
        )
    against = [n for n, (d, _) in evidence.items() if d <= -ORGAN_MARGIN_MM]
    if any(evidence[n][1] for n in against):
        outcome = Outcome.FAIL
        message = (
            "The computer could not confirm which side of the images is left. "
            "No model is made until a person checks the orientation."
        )
    elif against or any(d < ORGAN_MARGIN_MM for d, _ in evidence.values()):
        outcome = Outcome.WARN
        message = "This check could not settle which side of the images is left."
    else:
        outcome = Outcome.PASS
        message = "This check of left and right gave no warning. It cannot rule out mirrored images."
    return GateResult(
        **common,
        outcome=outcome,
        message=message,
        values={
            "detects_mirrored_scan": False,
            "evidence": list(evidence),
            "signed_distance_mm": [round(d, 1) for d, _ in evidence.values()],
            "cut_by_the_scan": [n for n, (_, firm) in evidence.items() if not firm],
            "against": against,
            "margin_mm": ORGAN_MARGIN_MM,
        },
    )


def _paired_sides(volume: Volume, found: dict[str, Labelled]) -> GateResult:
    names, distances, small = [], [], []
    for left, right in pairs(found):
        name = left.key.replace("_left", "")
        names.append(name)
        distances.append(round(float(left.centroid[0] - right.centroid[0]), 1))
        if min(left.n_voxels, right.n_voxels) * volume.voxel_volume_mm3 < MIN_EVIDENCE_MM3:
            small.append(name)
    common = {"gate": 2, "check": "paired_sides", "kind": "hard"}
    if not names:
        return GateResult(
            **common,
            outcome=Outcome.NOT_RUN,
            message="No pair of left and right outlines was made, so they cannot be compared.",
            values={"detects_mirrored_scan": False},
        )
    swapped = [n for n, d in zip(names, distances, strict=True) if d <= -PAIR_MARGIN_MM]
    unclear = [n for n, d in zip(names, distances, strict=True) if abs(d) < PAIR_MARGIN_MM]
    if [n for n in swapped if n not in small]:
        outcome = Outcome.FAIL
        message = "A left outline and its right partner are on the wrong sides of each other. A person must check left and right."
    elif swapped or unclear or set(names) <= set(small):
        outcome = Outcome.WARN
        message = "Some pairs of outlines are too close together or hold too few voxels to confirm left and right."
    else:
        outcome = Outcome.PASS
        message = "Every left outline is on the expected side of its partner. This check cannot rule out mirrored images."
    return GateResult(
        **common,
        outcome=outcome,
        message=message,
        values={
            "detects_mirrored_scan": False,
            "pairs": names,
            "left_minus_right_mm": distances,
            "swapped": swapped,
            "too_small": small,
            "margin_mm": PAIR_MARGIN_MM,
        },
    )


def _vessel_sides(volume: Volume, found: dict[str, Labelled]) -> GateResult:
    common = {"gate": 2, "check": "vessel_sides", "kind": "soft"}
    aorta, cava = found.get("aorta"), found.get("inferior_vena_cava")
    slabs: list[float] = []
    if aorta and cava:
        a, c = aorta.points(volume), cava.points(volume)
        step = 10.0  # mm: compare the vessels at the same height, both can be slanted
        low, high = max(a[:, 2].min(), c[:, 2].min()), min(a[:, 2].max(), c[:, 2].max())
        for z in np.arange(low, high, step):
            pa = a[(a[:, 2] >= z) & (a[:, 2] < z + step)]
            pc = c[(c[:, 2] >= z) & (c[:, 2] < z + step)]
            if len(pa) and len(pc):
                slabs.append(float(pa[:, 0].mean() - pc[:, 0].mean()))
    if len(slabs) < 3:
        return GateResult(
            **common,
            outcome=Outcome.NOT_RUN,
            message="The two outlines this check compares were not both made over a common length.",
        )
    distance = float(np.median(slabs))
    if distance >= VESSEL_MARGIN_MM:
        outcome = Outcome.PASS
        message = (
            "This check of left and right gave no warning. It cannot rule out mirrored images."
        )
    else:
        outcome = Outcome.WARN
        message = "The computer could not confirm which side of the images is left. Check the orientation."
    return GateResult(
        **common,
        outcome=outcome,
        message=message,
        values={
            "detects_mirrored_scan": False,
            "aorta_minus_cava_mm": round(distance, 1),
            "levels_compared": len(slabs),
            "margin_mm": VESSEL_MARGIN_MM,
        },
    )


def check_orientation(
    label_map: Volume, table: StructureTable, image: Volume | None = None
) -> list[GateResult]:
    """Run gate 2. All results cover the whole study. With ``image``, a heart that ends at
    padding counts as cut, like one that ends at the edge of the grid.

    A FAIL of a hard check must stop the pipeline (``GateResult.stops_pipeline``) until a
    person has looked. NOT_RUN means there was no evidence, and must not be shown as a pass.
    """
    found = measure(label_map, table, image)
    checks = (_heart_tip, _liver_spleen_size, _organ_sides, _paired_sides, _vessel_sides)
    return [check(label_map, found) for check in checks]


def heart_confirms_sides(results: list[GateResult]) -> bool:
    """Whether a whole heart was present and its shape puts left on the left (decision 24).

    When False, the report must say where left and right come from, whatever the other
    checks of the gate returned.
    """
    return any(r.check == "heart_tip" and r.outcome is Outcome.PASS for r in results)
