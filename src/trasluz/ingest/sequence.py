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
    #: The image type or the sequence's name says diffusion, whatever the b-value says.
    diffusion: bool = False
    echo_planar: bool = False


def classify_mr(t: MrTiming) -> str | None:
    """T1, T2, T2*, PD, STIR, FLAIR, DWI, TOF, or None when the tags do not settle it.

    An inversion time above zero counts as an inversion pulse, also when ``ScanningSequence`` does
    not list IR: DICOM asks for the tag only for inversion sequences, and Siemens and GE both write
    STIR series without the IR code. It does not count for gradient echoes, where vendors use it
    for a preparation pulse.
    """
    if t.max_b_value or t.diffusion:
        return "DWI"
    te, tr, ti = t.echo_time_ms, t.repetition_time_ms, t.inversion_time_ms
    inverted = bool(ti) and (
        t.inversion_recovery or not (t.gradient_echo or t.echo_planar or (tr or 0) < 1500)
    )
    if inverted:
        # Checked before the stated contrast: scanners label a STIR by its T1 or T2 weighting.
        if 80 <= ti <= 300:
            return "STIR"
        if ti >= 1500 and (te or 0) >= 60:
            return "FLAIR"
    if t.stated_contrast in _STATED:
        return _STATED[t.stated_contrast]
    if te is None or tr is None or t.gradient_echo or t.echo_planar:
        # Gradient-echo weighting also depends on flip angle and spoiling; echo-planar images are
        # diffusion or function, whose weighting echo and repetition time alone do not tell.
        return None
    if inverted:
        # Echo and repetition time do not give the weighting after an inversion pulse. The one
        # other usual case: T1 weighting by an inversion time near 800 ms with a short echo.
        return "T1" if 400 <= ti <= 1200 and te <= 30 else None
    if te <= 30 and tr <= 1200:
        return "T1"
    if tr >= 1500:
        return "T2" if te >= 60 else "PD"
    return None
