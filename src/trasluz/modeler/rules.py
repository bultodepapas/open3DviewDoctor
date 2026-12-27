"""What a candidate counts as: one table of limits, and the few lines that apply it.

A pixel is the scan's pixel within a slice, or the grid the labels were made on where that is
coarser. An interval is the distance between slices. Every limit is either gate 5's own
(docs/accuracy-and-verification.md) or a choice; ``SOURCE`` says which, and
docs/modeller.md shows what the pipeline's own surfaces score on public data.

    measured      inside every limit of KEEP: the part keeps the tier and state it had
    modelled      not measured, contradicts no slice: tier C, "check with care", marked
    illustration  a plain continuation beyond the scan: tier D, marked, a separate object
    rejected      anything else; the measured surface stays

Only this module accepts. A person, the modeller or the auditor can only lower what it says.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

from trasluz.core.structures import State, Tier, lowest_tier

from .measures import Numbers
from .records import Decision, PartVerdict, Role

VERSION = "1"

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

SOURCE = {
    "volume_pct": "gate 5",
    "volume_thin_pct": "gate 5",
    "label_p95_voxels": "gate 5",
    "label_max_voxels": "gate 5",
    "outline_p95_px": "gate 5's one voxel, read on the scan's own slices",
    "new_px": "measured: just above what the library does to 19 public surfaces with its defaults",
    "alone_px": "measured: likewise (0.81 pixels). It equals the height of a narrow lump",
    "surface_px": "measured: just above the largest value of 74 pipeline surfaces (1.29 pixels)",
}

_TIERS = {"modelled": Tier.C, "illustration": Tier.D}


class Check(NamedTuple):
    """One number with its limits. ``keep``: to count as measured. ``show``: to be shown at all."""

    number: str
    reason: str
    keep: float | None
    show: float | None


def limits() -> dict[str, dict[str, float]]:
    return {"measured": KEEP, "modelled": MODELLED, "illustration": GHOST}


def checks(n: Numbers, role: Role) -> list[Check]:
    """The table: every number that is compared with a limit, for this part."""
    px, gap = float(n["pixel_mm"]), float(n.get("interval_mm") or 0)
    if role == "ghost":
        return [
            Check("inside_scan_mm", "inside_the_scan", None, GHOST["inside_scan_mm"]),
            Check("outside_face_px", "wider_than_the_cut", None, GHOST["outside_face_px"]),
            Check("length_mm", "too_long", None, GHOST["length_mm"]),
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
    table = [
        Check("added_beyond_gaps_px" if estimate else "added_max_px", "added", None, shown),
        Check("removed_max_px", "removed", None, shown),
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
    if "change_max_mm" in n:
        apart = max(k["change_px"] * px, k["change_intervals"] * gap)
        table += [
            Check("change_max_mm", "far_from_measured_model", apart, None),
            Check("added_new_px", "local_change", k["new_px"], None),
            Check("removed_new_px", "local_change", k["new_px"], None),
            Check("outline_new_px", "local_change", k["new_px"], None),
            Check("change_alone_px", "local_change", k["alone_px"], m["alone_px"]),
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
    return ("rejected", found) if found else ("illustration", ["ghost"])


_RULES: dict[Role, Callable[[Numbers, Role, Numbers], tuple[Decision, list[str]]]] = {
    "surface": _surface,
    "estimate": _surface,
    "bridge": _bridge,
    "ghost": _ghost,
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
) -> PartVerdict:
    """The verdict on one part. ``tier`` and ``state`` are those of the measured structure."""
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
    if v.role in ("surface", "estimate") and "added_max_px" not in n:
        return out  # an open or inverted surface: nothing else could be measured
    for c in checks(n, v.role):
        value, limit = n.get(c.number), c.keep if c.keep is not None else c.show
        used = None if value is None or not limit else abs(float(value)) / limit
        out.append(Reading(c.number, None if value is None else float(value), c.keep, c.show, used))
    return sorted(out, key=lambda r: -(r.used if r.used is not None else float("inf")))
