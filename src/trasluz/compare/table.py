"""A comparison as plain text for a terminal. The words are 'differs by', never a judgement."""

from __future__ import annotations

import re
from collections.abc import Sequence

from trasluz.core.making import Setting
from trasluz.modeler.records import Worker

from .records import AgentSide, CheckDiffers, Comparison, RunSide, StructureCompared, Surfaces

_HASH = re.compile(r"[0-9a-f]{40,64}")
_WIDEST = 44


def as_table(c: Comparison) -> str:
    """What differs, structures with the largest distance first, and one line for the rest."""
    lines = [
        _run("A", c.a),
        _run("B", c.b),
        "",
        "Same images." if c.same_images else f"NOT the same images. {c.images_differ} A distance "
        "below means something only if both use the same patient coordinates.",
        "Same label map." if c.same_label_map else "The label maps differ.",
        "",
        *_how_made(c),
        "",
        *_structures(c),
    ]
    if c.study_checks:
        lines += ["", "Checks of the whole study that differ:", *_checks(c.study_checks)]
    if c.agents:
        lines += ["", *_agents(c)]
    lines += ["", *_times(c), "", "Neither run is the truth: this says by how much they differ."]
    return "\n".join(lines)


def _run(name: str, r: RunSide) -> str:
    counts = ", ".join(f"{n} {state.value}" for state, n in r.states.items() if n)
    made = f"run {r.run_id}" if r.run_id else "run without a record of its making"
    return f"{name}: {made}, trasluz {r.program_version}, {r.status}; {counts or 'no structure'}"


def _how_made(c: Comparison) -> list[str]:
    how = c.how_made
    if how.taken_from == "report":
        lines = ["How they were made: not recorded for both runs. From the fidelity reports:"]
    elif how.same_recipe:
        lines = ["How they were made: in the same way."]
    else:
        lines = ["How they were made differs in:"]
    if not how.differences:
        return lines if how.taken_from == "making" else [*lines, "  no difference found"]
    rows = [
        (
            d.field,
            _value(d.a) if d.present_in != "b" else "(none)",
            _value(d.b) if d.present_in != "a" else "(none)",
        )
        for d in how.differences
    ]
    return [*lines, *_columns(("field", "A", "B"), rows)]


def _value(v: Setting) -> str:
    if isinstance(v, list):
        text = ", ".join(_value(x) for x in v)
    elif isinstance(v, bool):
        text = "yes" if v else "no"
    elif isinstance(v, float):
        text = f"{v:.6g}"
    elif isinstance(v, str) and _HASH.fullmatch(v):
        text = v[:12]
    else:
        text = "-" if v is None else str(v)
    return text if len(text) <= _WIDEST else text[: _WIDEST - 1] + "…"


def _structures(c: Comparison) -> list[str]:
    only = {side: [s.key for s in c.structures if s.present_in == side] for side in ("a", "b")}
    both = [s for s in c.structures if s.present_in == "both"]
    lines = [f"What came out: {len(both)} structures in both runs."]
    lines += [f"Only in {n.upper()}: {', '.join(keys)}" for n, keys in only.items() if keys]
    differ = [s for s in both if _differs(s)]
    if differ:
        differ.sort(key=lambda s: -(s.surfaces.larger.p95_mm if s.surfaces else -1.0))
        head = ("structure", "state", "tier", "volume A", "volume B", "differs by", "surfaces: mean",
                "95 %", "largest", "A from labels", "B from labels")  # fmt: skip
        lines += _columns(head, [_row(s) for s in differ])
        lines.append(
            "  Volumes in ml, distances in mm, the larger of the two directions. 'from labels': 95 %"
        )
        lines.append("  distance of a run's surface from the voxel boundary of its own labels (gate 5).")
    if len(differ) < len(both):
        lines.append(f"No difference in {len(both) - len(differ)} structures.")
    checks = [(s.key, s.checks) for s in both if s.checks]
    if checks:
        lines.append("Checks that differ:")
        lines += [line for key, found in checks for line in _checks(found, key)]
    return lines


def _differs(s: StructureCompared) -> bool:
    return (
        s.surfaces is None
        or not s.surfaces.identical
        or bool(s.volume_difference_mm3 or s.checks)
        or (s.a.state, s.a.tier) != (s.b.state, s.b.tier)
    )


def _row(s: StructureCompared) -> tuple[str, ...]:
    a, b = s.a, s.b
    share = s.volume_difference_pct
    return (
        s.key,
        _pair(a.state.value, b.state.value),
        _pair(a.tier.value, b.tier.value),
        _ml(a.volume_mm3),
        _ml(b.volume_mm3),
        "-" if share is None else f"{share:+.1f} %",
        *_distances(s.surfaces),
        *(_mm(x.round_trip.deviation_p95_mm if x.round_trip else None) for x in (a, b)),
    )


def _pair(a: str, b: str) -> str:
    return a if a == b else f"{a} -> {b}"


def _ml(mm3: float | None) -> str:
    return "-" if mm3 is None else f"{mm3 / 1000:.2f}"


def _mm(v: float | None) -> str:
    return "-" if v is None else f"{v:.2f}"


def _distances(s: Surfaces | None) -> tuple[str, str, str]:
    if s is None:
        return "-", "-", "-"
    d = s.larger
    return _mm(d.mean_mm), _mm(d.p95_mm), _mm(d.max_mm)


def _checks(found: list[CheckDiffers], key: str | None = None) -> list[str]:
    def said(outcomes: Sequence) -> str:
        return ", ".join(o.value for o in outcomes) or "(none)"

    where = f"{key}, " if key else ""
    return [f"  {where}gate {d.gate} {d.check}: A {said(d.a)}, B {said(d.b)}" for d in found]


def _agents(c: Comparison) -> list[str]:
    lines = ["Versions that an AI agent worked on:"]
    for name, side in (("A", c.agents.a), ("B", c.agents.b)):
        lines.append(f"  {name}: {_agent(side)}")
        if side:
            lines.append(f"     {_who(side)}")
    lines += _instructions(c.agents.a, c.agents.b)
    rows = []
    for d in c.agents.decisions:
        found = [
            next((p.from_measured for p in s.parts if (p.key, p.part) == (d.key, d.part)), None)
            if s
            else None
            for s in (c.agents.a, c.agents.b)
        ]
        between = c.agents.between.get(d.key) if d.part == "main" else None
        rows.append(
            (
                d.key if d.part == "main" else f"{d.key} {d.part}",
                d.a or "(not worked on)",
                d.b or "(not worked on)",
                *(_mm(f.larger.p95_mm if f else None) for f in (*found, between)),
            )
        )
    if rows:
        head = ("part", "counts in A as", "counts in B as", "A from measured", "B from measured",
                "A from B")  # fmt: skip
        lines += _columns(head, rows)
        lines.append("  Distances in mm, 95 % of the surface, the larger of the two directions.")
    return lines


def _agent(side: AgentSide | None) -> str:
    if side is None:
        return "no such version"
    counts = ", ".join(f"{n} {what}" for what, n in side.counts.items() if n) or "no part"
    stale = "" if side.of_this_model else "; made from another model than the one in the folder"
    number = f"version {side.version}, " if side.version else ""
    return (
        f"{number}made by {side.made_by}, rules {side.rules_version}, audit {side.audit}; "
        f"{counts}{stale}"
    )


def _who(side: AgentSide) -> str:
    said = [f"modeller: {_names(side.modellers) or 'not recorded'}"]
    if side.steps is not None:
        said.append(f"{side.steps} steps, {side.steps_kept} kept")
    if side.submission is not None:
        said.append(f"handed in {side.submission}x")
    if side.auditors:
        said.append(f"auditor: {_names(side.auditors)}, {side.audit_rounds} rounds")
    return "; ".join(said)


def _names(workers: Sequence[Worker]) -> str:
    def name(w: Worker) -> str:
        answered = w.reported_model not in (None, w.model)
        return f"{w.provider} {w.model}" + (f" (answered as {w.reported_model})" if answered else "")

    return ", ".join(dict.fromkeys(name(w) for w in workers))


def _instructions(a: AgentSide | None, b: AgentSide | None) -> list[str]:
    """Two models are compared fairly only if they were told the same."""
    if not (a and b and a.modellers and b.modellers):
        return []
    told = [{w.instructions_sha256 for w in s.modellers} for s in (a, b)]
    given = [{x for w in s.modellers for x in w.skills.items()} for s in (a, b)]
    lines = [] if told[0] == told[1] else ["  The modellers' system prompts differ."]
    skills = sorted({name for name, _ in given[0] ^ given[1]})
    return lines + ([f"  Skills that differ: {', '.join(skills)}"] if skills else [])


def _times(c: Comparison) -> list[str]:
    names = list(dict.fromkeys([*c.a.seconds, *c.b.seconds]))
    if not names:
        return ["No times were recorded."]
    rows = [(n, *(_time(r.seconds.get(n)) for r in (c.a, c.b))) for n in names]
    rows.append(("all", *(_time(sum(r.seconds.values())) for r in (c.a, c.b))))
    return [
        "Seconds per stage:",
        *_columns(("stage", "A", "B"), rows),
        *(f"  {n} on {_machine(r)}" for n, r in (("A", c.a), ("B", c.b))),
    ]


def _time(v: float | None) -> str:
    return "-" if v is None else f"{v:.1f}"


def _machine(r: RunSide) -> str:
    m = r.machine
    if m is None:
        return "a machine that was not recorded"
    parts = [m.cpu, f"{m.cores} cores" if m.cores else "", f"{m.memory_gb:g} GB" if m.memory_gb else ""]
    return ", ".join(p for p in (*parts, m.gpu or "no GPU used") if p)


def _columns(head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """Text to the left, and every column as wide as its widest entry."""
    widths = [max(len(r[n]) for r in (head, *rows)) for n in range(len(head))]
    return [
        "  " + "  ".join(x.ljust(w) for x, w in zip(r, widths, strict=True)).rstrip()
        for r in (head, *rows)
    ]


__all__ = ["as_table"]
