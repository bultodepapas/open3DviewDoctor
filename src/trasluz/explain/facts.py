"""The L1 payload: the structured facts an explanation may be written from.

Only whitelisted fields of the fidelity report are read. Free text in the report
(reasons, gate messages, limits, tool parameters, the reviewer) is never copied:
it is replaced by codes that point to approved wording. Dates, hashes, structure
keys and file names stay behind.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.gates import GateResult, Outcome, derive_state
from trasluz.core.report import NOTICE_EN, NOTICE_ES, FidelityReport, StructureReport
from trasluz.core.structures import Side, State, StructureTable, Tier

from .phrases import Audience, find_terms, load, sides_in, words

# Above this voxel side a structure cannot be tier A (docs/accuracy-and-verification.md).
THIN_SLICE_MM = 1.25
#: Entry of ``limits`` that says millimetres in the file cannot be relied on.
_NO_SCALE = "scale_unconfirmed"

_NAME = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9 .,()'’-]{1,120}")
_MODALITIES = {"CT", "MR", "CBCT"}
_SEVERITY = [Outcome.NOT_RUN, Outcome.PASS, Outcome.WARN, Outcome.FAIL]
_EDGE_CHECK = "touches_scan_edge"
#: Two series of the study compared. A difference is said, whatever its outcome: it may not lower a state.
_SERIES_CHECK = "second_series"

# Gate 3 covers several checks. A recognised identifier gives a more specific subject;
# anything else falls back to the wording for the gate.
_CHECK_SUBJECTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"component|fragment|pieces"), "pieces"),
    (re.compile(r"min\w*_volume|volume_min|small_volume"), "min_volume"),
    (re.compile(r"laterality|paired_side"), "laterality"),
    (re.compile(r"intensity|hounsfield|(^|_)hu(_|$)"), "intensity"),
    (re.compile(r"(^|_)(count|order|sequence)(_|$)"), "order"),
)

QuantityKind = Literal[
    "volume",
    "volume_change",
    "deviation_p95",
    "deviation_max",
    "voxel_size",
    "slice_spacing",
    "count_all",
    "count_consistent",
    "count_check_with_care",
    "count_not_reliable",
]


class FactsError(ValueError):
    """The report contradicts itself or holds content that must not be explained."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Quantity(_Model):
    """A number the text may refer to by ``{{n:<id>}}``. The code writes it, never the model."""

    id: str
    kind: QuantityKind
    values: tuple[float, ...]
    unit: Literal["cm3", "mm", "%", "structures"]
    structure_id: str | None = None
    partial: bool = Field(default=False, description="Covers only the part inside the scan.")


class GateFact(_Model):
    gate: int
    outcome: Outcome = Field(description="The worst outcome among the checks that ran.")
    incomplete: bool = Field(default=False, description="Other checks of this gate did not run.")


class ReasonFact(_Model):
    code: str = Field(description="Key of an approved phrase, never text from the report.")
    outcome: Literal["warn", "fail"] | None = None


class StructureFact(_Model):
    id: str
    clinical_name: str
    name_en: str
    name_es: str
    side: Side | None
    tier: Tier
    state: State
    reasons: tuple[ReasonFact, ...] = ()
    gates: tuple[GateFact, ...] = ()


class Facts(_Model):
    content_level: Literal["L1"] = "L1"
    modality: str
    best_possible_tier: Tier
    limits: tuple[str, ...]
    study_gates: tuple[GateFact, ...]
    overlay_reviewed: bool
    structures: tuple[StructureFact, ...]
    quantities: tuple[Quantity, ...]
    not_assessed: tuple[str, ...]
    notice_en: str = NOTICE_EN
    notice_es: str = NOTICE_ES

    def structure(self, structure_id: str) -> StructureFact:
        for s in self.structures:
            if s.id == structure_id:
                return s
        raise KeyError(structure_id)

    def for_audience(self, audience: Audience) -> Facts:
        """What this audience's text is written from. The patient view shows no measurements,
        so they are not sent either."""
        if audience == "clinician":
            return self
        kept = tuple(q for q in self.quantities if q.unit == "structures")
        return self.model_copy(update={"quantities": kept})


def structure_ids(report: FidelityReport) -> dict[str, str]:
    """Opaque id -> structure key. Kept on this side; the payload carries only the id."""
    return {f"s{n}": s.key for n, s in enumerate(report.structures, start=1)}


def _check_name(name: str, key_id: str) -> str:
    if not _NAME.fullmatch(name):
        raise FactsError(f"structure {key_id}: a name is empty, too long or has odd characters")
    disease = load("forbidden_terms.json")["categories"]["disease"]
    if find_terms(disease["en"] + disease["es"], words(name)):
        raise FactsError(f"structure {key_id}: a name matches the disease word list")
    return name


def table_problem(table: StructureTable) -> str | None:
    """Why this table may not be used for a run, or None. The offending text is not repeated.

    Its names and keys reach the model, the report and the viewer, so they are held to the
    same rules as text. The label number tells the operator which row to look at.
    """
    category = load("forbidden_terms.json")["categories"]["disease"]
    excluded = category["en"] + category["es"]
    for s in table.structures:
        row = f"the row of label {s.label} in the structure table"
        key = words(s.key.replace("_", " "))
        for text in (s.clinical_name, s.name_en, s.name_es):
            if not _NAME.fullmatch(text):
                return f"{row} has a name that is empty, too long or has odd characters"
        names = [words(s.clinical_name), words(s.name_en), words(s.name_es)]
        other = words(" ".join(filter(None, (s.group, s.model, s.snomed_code))).replace("_", " "))
        if any(find_terms(excluded, w) for w in (*names, key, other)):
            return f"{row} uses a word that this program does not show"
        if (sides := sides_in(key) - {"relative"}) and sides != {s.side}:
            return f"{row} has a key that contradicts its side"
        if any((sides := sides_in(w) - {"relative"}) and s.side not in sides for w in names):
            return f"{row} has a name that contradicts its side"
    return None


def _check_side(s: StructureReport, key_id: str) -> None:
    if s.side is None:
        return
    key_words = words(s.key.replace("_", " "))
    for text in (words(s.name_en), words(s.name_es), words(s.clinical_name), key_words):
        named = sides_in(text)
        if named and s.side not in named:
            raise FactsError(f"structure {key_id}: its name or key contradicts its side")


def _worst_per_gate(results: Iterable[GateResult]) -> tuple[GateFact, ...]:
    outcomes: dict[int, list[Outcome]] = {}
    for r in results:
        outcomes.setdefault(r.gate, []).append(r.outcome)
    facts = []
    for number, found in sorted(outcomes.items()):
        worst = max(found, key=_SEVERITY.index)
        skipped = Outcome.NOT_RUN in found and worst is not Outcome.NOT_RUN
        facts.append(GateFact(gate=number, outcome=worst, incomplete=skipped))
    return tuple(facts)


def _reason_code(result: GateResult) -> str:
    if result.gate == 3:
        for pattern, subject in _CHECK_SUBJECTS:
            if pattern.search(result.check):
                return subject
    return f"gate_{result.gate}"


def _reasons(s: StructureReport) -> tuple[ReasonFact, ...]:
    flagged = [r for r in s.gates if r.outcome in (Outcome.WARN, Outcome.FAIL)]
    at_edge = s.touches_scan_edge
    if at_edge is None:
        at_edge = any(r.check == _EDGE_CHECK for r in flagged)
    reasons = [ReasonFact(code="scan_edge")] if at_edge else []
    for r in flagged:
        if (at_edge and r.check == _EDGE_CHECK) or r.check == _SERIES_CHECK:
            continue
        reasons.append(ReasonFact(code=_reason_code(r), outcome=r.outcome.value))
    compared = [r for r in s.gates if r.check == _SERIES_CHECK]
    if any(r.outcome is Outcome.WARN or r.values.get("differs") is True for r in compared):
        reasons.append(ReasonFact(code="series_differ"))
    if all(r.outcome is Outcome.NOT_RUN for r in s.gates):
        # An empty list of checks counts as "consistent" in the core. The reader must know.
        reasons.append(ReasonFact(code="unchecked"))
    if not reasons and s.state is not State.CONSISTENT:
        reasons.append(ReasonFact(code="in_report"))
    return tuple(dict.fromkeys(reasons))


def _structure_fact(s: StructureReport, key_id: str) -> StructureFact:
    _check_side(s, key_id)
    if s.state is State.CONSISTENT and derive_state(s.gates) is not State.CONSISTENT:
        raise FactsError(f"structure {key_id}: marked consistent although a check gave a warning")
    return StructureFact(
        id=key_id,
        clinical_name=_check_name(s.clinical_name, key_id),
        name_en=_check_name(s.name_en, key_id),
        name_es=_check_name(s.name_es, key_id),
        side=s.side,
        tier=s.tier,
        state=s.state,
        reasons=_reasons(s),
        gates=_worst_per_gate(s.gates),
    )


def _finite(value: float, what: str) -> float:
    if not math.isfinite(value):
        raise FactsError(f"{what} is not a finite number")
    return float(value)


def _structure_quantities(s: StructureReport, key_id: str) -> list[Quantity]:
    """Measurements are allowed for tiers A and B only, and not for a shape we do not show."""
    if s.tier not in (Tier.A, Tier.B) or s.state is State.NOT_RELIABLE:
        return []
    found: list[Quantity] = []

    def add(prefix: str, kind: QuantityKind, value: float | None, unit: str, **extra) -> None:
        if value is not None:
            number = _finite(value, f"{kind} of {key_id}")
            found.append(
                Quantity(id=f"{prefix}_{key_id}", kind=kind, values=(number,), unit=unit,
                         structure_id=key_id, **extra)
            )

    volume = None if s.volume_mm3 is None else s.volume_mm3 / 1000
    add("vol", "volume", volume, "cm3", partial=bool(s.touches_scan_edge))
    if s.mesh is not None:
        add("volchange", "volume_change", s.mesh.volume_change_pct, "%")
        add("dev95", "deviation_p95", s.mesh.deviation_p95_mm, "mm")
        add("devmax", "deviation_max", s.mesh.deviation_max_mm, "mm")
    return found


def _study_quantities(report: FidelityReport) -> list[Quantity]:
    acq = report.acquisition
    voxel = tuple(_finite(v, "voxel size") for v in acq.voxel_size_mm)
    found = [Quantity(id="voxel_size", kind="voxel_size", values=voxel, unit="mm")]
    if acq.slice_spacing_mm is not None:
        spacing = _finite(acq.slice_spacing_mm, "slice spacing")
        found.append(
            Quantity(id="slice_spacing", kind="slice_spacing", values=(spacing,), unit="mm")
        )
    counts = {"count_all": len(report.structures)}
    for state in State:
        n = sum(s.state is state for s in report.structures)
        if n:
            counts[f"count_{state.value}"] = n
    found += [
        Quantity(id=k, kind=k, values=(float(n),), unit="structures") for k, n in counts.items()
    ]
    return found


def _match_phrases(texts: list[str], section: str) -> tuple[list[str], list[str]]:
    """Codes for report strings that equal a code or its approved English wording, and the rest."""
    by_text: dict[str, str] = {}
    for code, wording in load("phrases.json")[section].items():
        by_text[" ".join(words(code.replace("_", " ")))] = code
        by_text[" ".join(words(wording["en"]))] = code
    codes, unknown = [], []
    for text in texts:
        code = by_text.get(" ".join(words(text.replace("_", " "))))
        if code is None:
            unknown.append(text)
        else:
            codes.append(code)
    return codes, unknown


def _codes(base: list[str], texts: list[str], section: str) -> tuple[str, ...]:
    codes, unknown = _match_phrases(texts, section)
    ordered = [c for c in dict.fromkeys(base + codes) if c != "in_report"]
    if unknown or "in_report" in codes:
        ordered.append("in_report")
    return tuple(ordered)


def _limits(report: FidelityReport) -> tuple[str, ...]:
    acq = report.acquisition
    base = ["small_detail"]
    if max(acq.largest_voxel_side_mm, acq.slice_spacing_mm or 0.0) > THIN_SLICE_MM:
        base.append("thick_slices")
    return _codes(base, acq.limits, "limit")


def unmapped_phrases(report: FidelityReport) -> list[str]:
    """Entries of ``limits`` and ``not_assessed`` that have no approved wording yet. The text
    then points to the fidelity report instead of repeating them. For the operator only."""
    return (
        _match_phrases(report.acquisition.limits, "limit")[1]
        + _match_phrases(report.not_assessed, "not_assessed")[1]
    )


def build_facts(report: FidelityReport) -> Facts:
    """Reduce a report to the L1 payload. Raises :class:`FactsError` if it contradicts itself."""
    ids = structure_ids(report)
    modality = report.acquisition.modality.strip().upper()
    quantities = _study_quantities(report)
    for key_id, s in zip(ids, report.structures, strict=True):
        quantities += _structure_quantities(s, key_id)
    if _NO_SCALE in report.acquisition.limits:
        quantities = [q for q in quantities if q.unit not in ("mm", "cm3")]
    return Facts(
        modality=modality if modality in _MODALITIES else "other",
        best_possible_tier=report.best_possible_tier,
        limits=_limits(report),
        study_gates=_worst_per_gate(report.study_gates),
        overlay_reviewed=report.sign_off is not None,
        structures=tuple(
            _structure_fact(s, i) for i, s in zip(ids, report.structures, strict=True)
        ),
        quantities=tuple(quantities),
        not_assessed=_codes(
            ["disease", "outside_scan", "not_listed"], report.not_assessed, "not_assessed"
        ),
    )
