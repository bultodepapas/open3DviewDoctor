"""MR contrast class from standard tags only. Free-text descriptions are not used.

The limits below are the usual textbook ranges for spin-echo weighting at 1.5 T and 3 T. A series
outside them is ``None`` (unknown), never a guess.
"""

from __future__ import annotations

from dataclasses import dataclass

_STATED = {
    "T1": "T1",
    "T2": "T2",
    "T2_STAR": "T2*",
    "PROTON_DENSITY": "PD",
    "STIR": "STIR",
    "FLUID_ATTENUATED": "FLAIR",
    "DIFFUSION": "DWI",
    "TOF": "TOF",
}


@dataclass(frozen=True)
class MrTiming:
    echo_time_ms: float | None = None
    repetition_time_ms: float | None = None
    inversion_time_ms: float | None = None
    inversion_recovery: bool = False
    gradient_echo: bool = False
    spin_echo: bool = False
    stated_contrast: str = ""
    max_b_value: float | None = None


def classify_mr(t: MrTiming) -> str | None:
    """T1, T2, T2*, PD, STIR, FLAIR, DWI, TOF, or None when the tags do not settle it."""
    if t.max_b_value:
        return "DWI"
    if t.inversion_recovery and t.inversion_time_ms:
        # Checked before the stated contrast: scanners label a STIR by its T1 or T2 weighting.
        if 80 <= t.inversion_time_ms <= 300:
            return "STIR"
        if t.inversion_time_ms >= 1500 and (t.echo_time_ms or 0) >= 60:
            return "FLAIR"
    if t.stated_contrast in _STATED:
        return _STATED[t.stated_contrast]
    te, tr = t.echo_time_ms, t.repetition_time_ms
    if te is None or tr is None or t.gradient_echo:
        return None  # gradient-echo weighting also depends on flip angle and spoiling
    if te <= 30 and tr <= 1200:
        return "T1"
    if tr >= 1500:
        return "T2" if te >= 60 else "PD"
    return None
