"""What a candidate counts as: one table of limits, and the few lines that apply it.

A pixel is the scan's pixel within a slice, or the grid the labels were made on where that is
coarser. An interval is the distance between slices. Every limit is either gate 5's own
(docs/accuracy-and-verification.md) or a choice; ``SOURCE`` says which, and
docs/modeller.md shows what the pipeline's own surfaces score on public data.

    measured      inside every limit of KEEP: the part keeps the tier and state it had
    modelled      not measured, contradicts no slice: tier C, "check with care", marked
    illustration  a plain continuation beyond the scan: tier D, marked, a separate object
    inferred      inside the scan, not confirmed by it: tier D, marked with what it rests on, a
                  separate object. Never raised to another kind, whatever supports it (decision 34)
    rejected      anything else; the measured surface stays

Only this module accepts. A person, the modeller or the auditor can only lower what it says.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

from trasluz.core.structures import State, Tier, lowest_tier

from .measures import Numbers
from .records import Basis, Decision, HeldOut, PartVerdict, Role

VERSION = "5"

#: To count as measured.
KEEP = {
    "volume_pct": 2.0,
    "volume_thin_pct": 5.0,
    "label_p95_voxels": 1.0,
    "label_max_voxels": 2.0,
    "outline_p95_px": 1.0,
    "new_px": 0.6,
    "alone_px": 1.0,
    "shift_in_slice_px": 0.25,
    "shift_across_intervals": 0.1,
    "change_px": 2.0,
    "change_intervals": 0.5,
}
#: To be shown at all, marked as modelled. ``surface`` for a surface that is not measured,
#: ``estimate`` for one rebuilt from features such as a tube.
MODELLED = {
    "volume_pct": 25.0,
    "surface_px": 1.5,
    "estimate_px": 2.0,
    "voxel_depth_px": 2.0,
    "alone_px": 2.0,
    "shift_in_slice_px": 0.5,
    "shift_across_intervals": 0.25,
    "crossing_share_pct": 0.1,
    "bridge_gap_intervals": 3.0,
    "bridge_stray_px": 1.0,
}
#: To be shown as an illustration beyond the scan.
GHOST = {"inside_scan_mm": 0.05, "outside_face_px": 0.5, "length_mm": 40.0}

#: Beyond the scan with the form of a reference shape. The end of a vertebra's processes lies up to
#: some 40 mm to either side of its middle; a spine scan rarely ends closer to it than that.
COMPLETION = {"inside_scan_mm": 0.05, "face_off_px": 2.0, "length_mm": 60.0}
#: To be shown as inferred, whatever it rests on. All are upper limits. ``unlike``: 0 looks like the
#: inside of the structure, 1 like what is around it. ``disagrees``: the share of the part that the
#: other basis that agrees best (first) and second best would not put there.
INFERRED = {
    "gap_to_own_mm": 0.05,
    "into_own_mm": 1.5,
    "into_other_px": 1.0,
    "on_other_pct": 2.0,
    "outside_images_mm": 0.05,
    "already_inferred_pct": 10.0,
    "all_inferred_pct": 30.0,
    "unlike": 0.8,
    "unlike_alone": 0.65,
    "other_unlike": 0.8,
    "first_disagrees_pct": 50.0,
    "second_disagrees_pct": 75.0,
}
#: And by what it rests on: the less there is behind it, the less it may add.
INFERRED_BY = {
    "reference_shape": {"volume_share_pct": 20.0, "reach_mm": 40.0, "residual_mm": 2.5},
    "symmetry": {"volume_share_pct": 15.0, "reach_mm": 30.0, "residual_mm": 1.0},
    "neighbour": {"volume_share_pct": 15.0, "reach_mm": 25.0, "residual_mm": 1.5},
    "drawn": {"volume_share_pct": 10.0, "reach_mm": 15.0},
}
#: Operations that take something from a reference shape.
REFERENCE_OPERATIONS = ("fit_reference", "complete", "infer_reference")

#: Operations that fill the gaps between the slices from a reference shape, and nothing else.
FILLED_BY = "fit_reference"
#: Among the numbers of a surface that was judged by the hidden slices between its slices.
FILLED = "hidden_slices_decide"

SOURCE = {
    "volume_pct": "gate 5",
    "volume_thin_pct": "gate 5",
    "label_p95_voxels": "gate 5",
    "label_max_voxels": "gate 5",
    "outline_p95_px": "gate 5's one voxel, read on the scan's own slices",
    "new_px": "measured: just above what the library does to 19 public surfaces with its defaults",
    "alone_px": "measured: likewise (0.81 pixels). It equals the height of a narrow lump",
    "unlike": "measured: see docs/modeller.md, Inferred parts",
    "unlike_alone": "measured: likewise",
    "first_disagrees_pct": "measured: likewise",
    "second_disagrees_pct": "measured: likewise",
    "volume_share_pct": "measured: above the largest right piece on public scans (11 %)",
    "residual_mm": "measured: just above the largest value of public vertebrae, by kind of basis",
    "surface_px": "measured: just above the largest value of 74 pipeline surfaces (1.29 pixels)",
}

_TIERS = {"modelled": Tier.C, "illustration": Tier.D, "inferred": Tier.D}


class Check(NamedTuple):
    """One number with its limits. ``keep``: to count as measured. ``show``: to be shown at all."""

    number: str
    reason: str
    keep: float | None
    show: float | None


def limits() -> dict[str, dict[str, float]]:
    return {
        "measured": KEEP, "modelled": MODELLED, "illustration": GHOST, "completion": COMPLETION,
        "inferred": INFERRED, **{f"inferred_{kind}": more for kind, more in INFERRED_BY.items()},
    }  # fmt: skip


def _inferred_checks(n: Numbers) -> list[Check]:
    limit = INFERRED | INFERRED_BY[str(n["basis"])]
    asked = int(n.get("bases_asked") or 0)
    # Where no other basis can be asked the pictures stand alone, and have to say more.
    looks = limit["unlike" if asked else "unlike_alone"]
    table = [
        Check("gap_to_own_mm", "not_attached", None, limit["gap_to_own_mm"]),
        Check("into_own_mm", "enters_the_measured_surface", None, limit["into_own_mm"]),
        Check("into_other_px", "enters_another_structure", None, limit["into_other_px"]),
        Check("on_other_pct", "enters_another_structure", None, limit["on_other_pct"]),
        Check("outside_images_mm", "outside_the_images", None, limit["outside_images_mm"]),
        Check("already_inferred_pct", "inferred_already", None, limit["already_inferred_pct"]),
        Check("volume_share_pct", "too_large_for_its_basis", None, limit["volume_share_pct"]),
        Check("all_inferred_pct", "too_much_inferred", None, limit["all_inferred_pct"]),
        Check("reach_mm", "too_far_for_its_basis", None, limit["reach_mm"]),
    ]
    if n["basis"] != "drawn":
        table.append(Check("residual_mm", "basis_does_not_fit", None, limit["residual_mm"]))
    if n.get("slices_cut"):
        table.append(Check("unlike", "looks_like_surroundings", None, looks))
    if "other_unlike" in n:
        reason = "another_series_speaks_against"
        table.append(Check("other_unlike", reason, None, limit["other_unlike"]))
    for count, name in enumerate(("first_disagrees_pct", "second_disagrees_pct"), 1):
        if asked >= count:
            table.append(Check(name, "other_bases_disagree", None, limit[name]))
    return table


def checks(n: Numbers, role: Role) -> list[Check]:
    """The table: every number that is compared with a limit, for this part."""
    if role == "inferred":
        return _inferred_checks(n)
    px, gap = float(n["pixel_mm"]), float(n.get("interval_mm") or 0)
    if role == "ghost":
        return [
            Check("inside_scan_mm", "inside_the_scan", None, GHOST["inside_scan_mm"]),
            Check("outside_face_px", "wider_than_the_cut", None, GHOST["outside_face_px"]),
            Check("length_mm", "too_long", None, GHOST["length_mm"]),
        ]
    if role == "completion":
        return [
            Check("inside_scan_mm", "inside_the_scan", None, COMPLETION["inside_scan_mm"]),
            Check("face_off_px", "does_not_meet_the_cut", None, COMPLETION["face_off_px"]),
            Check("length_mm", "too_long", None, COMPLETION["length_mm"]),
        ]
    if role == "bridge":
        longest = MODELLED["bridge_gap_intervals"] * gap
        return [
            Check("stray_max_px", "outside_the_gap", None, MODELLED["bridge_stray_px"]),
            Check("gap_mm", "gap_too_long", None, longest),
            Check("reach_mm", "does_not_reach", None, gap),
        ]
    estimate = role == "estimate"
    shown = MODELLED["estimate_px" if estimate else "surface_px"]
    volume = KEEP["volume_thin_pct" if n["thin"] else "volume_pct"]
    k, m = KEEP, MODELLED
    # Where the measured surface already lies as far out, that is not held against the part. The
    # numbers are missing where nothing was compared with the measured surface.
    added, removed = (
        f"{side}_{'changed' if f'{side}_changed_px' in n else 'max'}_px" for side in ("added", "removed")
    )
    table = [
        Check("added_beyond_gaps_px" if estimate else added, "added", None, shown),
        Check(removed, "removed", None, shown),
        Check("voxel_depth_max_px", "removed", None, m["voxel_depth_px"]),
        Check("volume_change_pct", "volume", volume, m["volume_pct"]),
        Check("shift_in_slice_px", "shifted", k["shift_in_slice_px"], m["shift_in_slice_px"]),
        Check(
            "shift_across_mm", "shifted",
            k["shift_across_intervals"] * gap, m["shift_across_intervals"] * gap,
        ),
        Check("voxel_change_pct", "volume", volume, None),
        Check("label_p95_voxels", "label_distance", k["label_p95_voxels"], None),
        Check("label_max_voxels", "label_distance", k["label_max_voxels"], None),
        Check("outline_p95_px", "outline", k["outline_p95_px"], None),
    ]  # fmt: skip
    apart, filled = max(k["change_px"] * px, k["change_intervals"] * gap), bool(n.get(FILLED))
    if filled:
        # Between the slices the test at hidden slices has decided. The slices themselves and what
        # lies past the first and the last of them keep their limits, and nothing may go further
        # from the measured surface than a measured part may.
        table = [c for c in table if c.number not in (added, removed)] + [
            Check("outline_max_px", "outline", None, shown),
            Check("ends_added_px", "added", None, shown),
            Check("ends_removed_px", "removed", None, shown),
            Check("ends_alone_px", "local_change", None, m["alone_px"]),
        ]
    if "change_max_mm" in n:
        table += [
            Check("change_max_mm", "far_from_measured_model", apart, apart if filled else None),
            Check("added_new_px", "local_change", k["new_px"], None),
            Check("removed_new_px", "local_change", k["new_px"], None),
            Check("outline_new_px", "local_change", k["new_px"], None),
            Check("change_alone_px", "local_change", k["alone_px"], None if filled else m["alone_px"]),
        ]
    return table


def _over(n: Numbers, name: str, limit: float | None) -> bool:
    """A number that is missing was not measured, and what was not measured does not pass."""
    value = n.get(name)
    return limit is not None and (value is None or abs(float(value)) > limit)


def not_measured(n: Numbers, role: Role = "surface") -> list[str]:
    """Why a surface does not count as measured. Empty: it does."""
    return list(dict.fromkeys(c.reason for c in checks(n, role) if _over(n, c.number, c.keep)))


def contradicts(n: Numbers, role: Role) -> list[str]:
    """Where a part disagrees with what the slices show. Such a part is never displayed."""
    found = [c.reason for c in checks(n, role) if _over(n, c.number, c.show)]
    if role in ("surface", "estimate"):
        found += ["piece_lost"] * (n["pieces_lost"] != 0) + ["piece_added"] * (n["pieces_added"] != 0)
    return list(dict.fromkeys(found))


def _broken(n: Numbers, measured: Numbers) -> list[str]:
    """Faults that no kind of part may have."""
    found = []
    if not n.get("watertight"):
        found.append("not_closed")
    elif not n.get("faces_outward"):
        found.append("inside_out")
    crossing = n.get("crossing_triangles")
    if crossing is not None:
        room = float(measured.get("crossing_triangles") or 0)
        room += MODELLED["crossing_share_pct"] / 100 * float(n.get("triangles") or 0)
        if crossing > room:
            found.append("crosses_itself")
    return found


def _wrong_place(n: Numbers) -> list[str]:
    found = []
    if n["other_share"] > n["own_share"]:
        found.append("another_structure")
    if n["agreement_mirrored"] > n["agreement"] + 0.01:
        found.append("mirrored")
    return found


def hidden_slices_decide(role: Role, made_with: list[str], held_out: HeldOut | None) -> bool:
    """Whether the test at hidden slices may stand in for the limits between the slices.

    Only for a surface that the library alone made, with a reference shape, and whose way of filling
    came at least as close to hidden slices as the pipeline's. A script may have changed anything.
    """
    ours = role == "surface" and FILLED_BY in made_with and "script" not in made_with
    return bool(ours and held_out is not None and held_out.as_good)


def _surface(n: Numbers, role: Role, measured: Numbers) -> tuple[Decision, list[str]]:
    faults = _broken(n, measured)
    if "not_closed" in faults or "inside_out" in faults:
        return "rejected", faults  # nothing else could be measured
    faults += _wrong_place(n) + contradicts(n, role)
    if faults:
        return "rejected", faults
    if role == "estimate":
        return "modelled", ["estimate"]
    why = not_measured(n)
    if n.get(FILLED):
        return "modelled", ["filled_from_reference", *why]
    return ("modelled", why) if why else ("measured", [])


def _bridge(n: Numbers, role: Role, measured: Numbers) -> tuple[Decision, list[str]]:
    if faults := _broken(n, {}):
        return "rejected", faults
    if not n["gaps"]:
        return "rejected", ["no_gap"]
    found = contradicts(n, role)
    return ("rejected", found) if found else ("modelled", ["bridge"])


def _ghost(n: Numbers, role: Role, measured: Numbers) -> tuple[Decision, list[str]]:
    if not n["cut_by_scan"]:
        return "rejected", ["not_cut_by_scan"]
    found = contradicts(n, role)
    return ("rejected", found) if found else ("illustration", [role])


def _inferred(n: Numbers, role: Role, measured: Numbers) -> tuple[Decision, list[str]]:
    if faults := _broken(n, {}):
        return "rejected", faults
    found = ["several_bodies"] * (n["shells"] != 1) + contradicts(n, role)
    if not n.get("slices_cut") and not n.get("bases_asked"):
        found.append("nothing_supports_it")
    if found:
        return "rejected", found
    seen_elsewhere = float(n.get("other_outline_pct") or 0) >= OUTLINED_PCT
    return "inferred", [str(n["basis"])] + ["outlined_in_another_series"] * seen_elsewhere


#: From this share of the part on, another series is said to outline it as the same structure. It
#: is noted, and changes neither the kind nor the tier.
OUTLINED_PCT = 50.0


def weak_points(n: Numbers) -> list[str]:
    """What is not known about an inferred part, as cautions."""
    found = ["images_silent"] * (not n.get("slices_cut"))
    asked = int(n.get("bases_asked") or 0)
    return found + (["no_other_basis"] if not asked else ["one_other_basis"] * (asked == 1))


def basis_of(basis: Basis, made_with: list[str]) -> Basis:
    """A script may have changed anything, so from then on the part counts as drawn."""
    if basis.kind == "drawn" or "script" not in made_with:
        return basis
    return Basis(kind="drawn", agrees=basis.agrees)


_RULES: dict[Role, Callable[[Numbers, Role, Numbers], tuple[Decision, list[str]]]] = {
    "surface": _surface,
    "estimate": _surface,
    "bridge": _bridge,
    "ghost": _ghost,
    "completion": _ghost,
    "inferred": _inferred,
}


def judge(
    key: str,
    part: str,
    role: Role,
    numbers: Numbers,
    *,
    tier: Tier,
    state: State,
    measured: Numbers | None = None,
    cautions: list[str] | None = None,
    unchanged: bool = False,
    hidden_slices_decide: bool = False,
) -> PartVerdict:
    """The verdict on one part. ``tier`` and ``state`` are those of the measured structure.
    ``hidden_slices_decide``: what the function of that name says. It matters only to a surface that
    is rejected without it."""
    decision, reasons = _RULES[role](numbers, role, measured or {})
    if decision == "rejected" and hidden_slices_decide:
        numbers = {**numbers, FILLED: True}
        decision, reasons = _RULES[role](numbers, role, measured or {})
    cautions = list(cautions or [])
    verdict = PartVerdict(
        key=key,
        part=part,
        role=role,
        decision=decision,
        reasons=reasons,
        cautions=cautions,
        numbers=numbers,
        unchanged=unchanged,
    )
    if decision == "rejected":
        return verdict
    if decision == "measured":
        lowered = State.CARE if cautions and state is State.CONSISTENT else state
        return verdict.model_copy(update={"tier": tier, "state": lowered})
    return verdict.model_copy(
        update={
            "tier": lowest_tier(tier, _TIERS[decision]),
            "state": state if state is State.NOT_RELIABLE else State.CARE,
            "modelled_by_ai": True,
        }
    )


def with_reference(v: PartVerdict, made_with: list[str], held_out: HeldOut | None) -> PartVerdict:
    """A surface that took something from a reference shape counts as measured only if its way of
    filling the gaps came at least as close to hidden slices of this very scan as the pipeline's own
    way. Otherwise it stays an estimate, however well it passes every other check. Only lowers."""
    if v.decision != "measured" or not set(made_with) & set(REFERENCE_OPERATIONS):
        return v
    if held_out is not None and held_out.as_good:
        return v
    why = "reference_not_tested" if held_out is None else "reference_predicts_worse"
    return v.model_copy(
        update={
            "decision": "modelled", "reasons": [why], "modelled_by_ai": True,
            "tier": lowest_tier(v.tier, Tier.C),
            "state": v.state if v.state is State.NOT_RELIABLE else State.CARE,
        }
    )  # fmt: skip


# -- what a change is good for, and what an auditor should look at -----------------

#: What must change, and by how much, before it is called a gain. Choices.
GAIN = {
    "smoother_pct": 5.0,
    "predicts_better_pct": 3.0,
    "fewer_triangles_pct": 10.0,
}


def against(n: Numbers, measured: Numbers) -> Numbers:
    """The same numbers of the pipeline's own surface, for comparison. Nothing here has a limit."""
    out: Numbers = {
        f"{k}_measured": measured[k]
        for k in ("roughness_deg", "crossing_triangles", "triangles", "added_max_px", "removed_max_px")
        if measured.get(k) is not None
    }
    if "volume_change_pct" in n and "volume_change_pct" in measured:
        ours, theirs = (1 + float(m["volume_change_pct"]) / 100 for m in (n, measured))
        out["volume_from_measured_pct"] = 100 * (ours / theirs - 1)
    return out


def fall_pct(n: Numbers, name: str) -> float:
    """By how much a number is lower than that of the pipeline's surface, in percent."""
    now, before = n.get(name), n.get(f"{name}_measured")
    return 100 * (1 - float(now) / float(before)) if now is not None and before else 0.0


def gains(v: PartVerdict, held_out: tuple[float, float] | None = None) -> list[str]:
    """What a script can state in favour of a change. Empty: nothing.

    None of it says that a surface is closer to the body. ``held_out``: the errors of the part's
    way and of the pipeline's way at slices that were hidden from both.
    """
    if v.decision == "rejected":
        return []
    if v.role in ("bridge", "ghost", "completion", "inferred"):
        return ["joins_pieces"] if v.role == "bridge" else []
    n, found = v.numbers, []
    if fall_pct(n, "roughness_deg") >= GAIN["smoother_pct"]:
        found.append("smoother")
    if held_out and held_out[0] < (1 - GAIN["predicts_better_pct"] / 100) * held_out[1]:
        found.append("predicts_better")
    if (n.get("crossing_triangles") or 0) < (n.get("crossing_triangles_measured") or 0):
        found.append("fewer_crossings")
    if fall_pct(n, "triangles") >= GAIN["fewer_triangles_pct"]:
        found.append("fewer_triangles")
    return found


#: When a script points an auditor at a part. Choices, except where a comment says measured.
SIGN = {
    "close_to_limit_share": 0.9,
    #: Measured on public scans: experiments/agent-modeller, "Signs for the auditor".
    "one_place_px": 0.4,
    "one_place_area_pct": 0.3,
}


def signs(v: PartVerdict, gained: list[str], pieces: int) -> list[str]:
    """The audit reasons whose condition a script finds met. A place to look, not a decision.

    ``gained`` is what ``gains`` returned; ``pieces`` how many the scan shows of the structure.
    """
    n, found = v.numbers, []
    if v.decision == "rejected":
        return found  # it is not used, whatever an auditor says
    table = readings(v)
    counts = [r.keep if v.decision == "measured" and r.keep is not None else r.show for r in table]
    if any(r.value is None for r in table):
        found.append("numbers_missing")
    if any(
        r.value is not None and limit and abs(r.value) >= SIGN["close_to_limit_share"] * limit
        for r, limit in zip(table, counts, strict=True)
    ):
        found.append("close_to_limit")
    if v.role == "bridge":
        return found + ["doubtful_join"] * bool(n.get("gap_empty_slices"))
    if v.role in ("ghost", "completion"):
        return found
    if v.role == "inferred":
        found += ["images_say_little"] * bool({"images_silent", "no_other_basis"} & set(v.cautions))
        return found + ["drawn_without_reference"] * (n.get("basis") == "drawn")
    if not gained:
        found.append("no_benefit")
    alone, area = n.get("change_alone_px"), n.get("changed_area_pct")
    if None not in (alone, area) and (
        alone >= SIGN["one_place_px"] and area <= SIGN["one_place_area_pct"]
    ):
        found.append("looks_like_local_change")
    if v.decision == "modelled" and pieces == 1:
        found.append("too_much_modelled")
    return found


class Reading(NamedTuple):
    """A number beside its limits, for whoever has to correct or audit a part."""

    number: str
    value: float | None
    keep: float | None
    show: float | None
    used: float | None
    """Share of the tighter limit that is used up. Above 1: it is broken."""


def readings(v: PartVerdict) -> list[Reading]:
    """Every compared number, the one closest to its limit (or furthest past it) first."""
    n, out = v.numbers, []
    whole = {"surface": "added_max_px", "estimate": "added_max_px", "inferred": "gap_to_own_mm"}
    if whole.get(v.role, "pixel_mm") not in n:
        return out  # an open or inverted surface: nothing else could be measured
    for c in checks(n, v.role):
        value, limit = n.get(c.number), c.keep if c.keep is not None else c.show
        used = None if value is None or not limit else abs(float(value)) / limit
        out.append(Reading(c.number, None if value is None else float(value), c.keep, c.show, used))
    return sorted(out, key=lambda r: -(r.used if r.used is not None else float("inf")))
