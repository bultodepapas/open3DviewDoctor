"""What kind of picture an image is, read from what the scanner or workstation wrote about it.

Only original slices may carry a model. A projection, a reformat, a rendering or a map is computed
from other images, a planning view is not a volume, and fluoroscopy shows one place over time. The
rule leans to one side: a word that says "computed" is believed whatever the rest of the header
says, and a doubtful image is not a primary volume.

Vendors spell the same thing in many ways: ``MIP``, ``CT_SOM5 MIP``, ``MIP THIN``, ``MIN_IP``. So
values are compared word by word, never as a whole.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

#: Projections, reformats and renderings.
_RESHAPED = (
    r"MIP|MINIP|MNIP|MAXIP|MIPS|(MAX|MIN|MAXIMUM|MINIMUM|AVERAGE|MEAN) (IP|INTENSITY)"
    r"|PROJECTION|MPR|MPVR|CPR|CURVED|REFORMAT|REFORMATS|REFORMATTED|REFORMATTING|RESAMPLED"
    r"|VRT|VR|SSD|(VOLUME|SURFACE) (RENDER|RENDERED|RENDERING)"
)
#: Values computed pixel by pixel from several images.
_MAPS = (
    r"ADC|EADC|FA|TENSOR|CBF|CBV|MTT|TTP|TMAX|RELCBF|RELCBV|RELMTT"
    r"|SUB|SUBTRACTED|SUBTRACTION|STD DEVIATION|QUANTITY"
)
_COMPUTED = re.compile(rf"\b({_RESHAPED}|{_MAPS}|CSAMANIPULATED|CSAPARALLEL)\b")
#: "T1 MAP" is a term of the standard, and one vendor writes it on its plain weighted images, which
#: it also marks ORIGINAL. With DERIVED it is believed; with ORIGINAL it is a doubt.
_MAP = re.compile(r"\bMAP\b")
#: Free text says less than a coded value: only words that cannot mean anything else.
_COMPUTED_TEXT = re.compile(
    r"\b(MIP|MINIP|MIPS|MPR|(MAX|MIN|MAXIMUM|MINIMUM|AVERAGE) (IP|INTENSITY)|MULTIPLANAR"
    r"|REFORMAT|REFORMATS|REFORMATTED|REFORMATTING|VRT|(VOLUME|SURFACE) RENDER(ED|ING)?"
    r"|SUBTRACTION|SUBTRACTED)\b"
)
#: Codes of DICOM CID 7203 for images that no longer are slices of the scanner: pixel arithmetic,
#: reformats, renderings, projections, resampling, perfusion and diffusion analysis.
_COMPUTED_CODES = frozenset(
    [
        "113042",
        "113046",
        "113047",
        "113048",
        "113049",
        "113050",
        "113051",
        "113053",
        "113062",
        "113072",
        "113073",
        "113074",
        "113075",
        "113076",
        "113078",
        "113079",
        "113085",
        "129104",
        "129105",
        "129106",
        "125027",
    ]
)
_LOCALIZER = re.compile(r"\b(LOCALIZER|SCOUT|TOPOGRAM|SURVIEW|SCANOGRAM|SCANOSCOPE)\b")
_LOCALIZER_TEXT = re.compile(
    r"(?<![a-z])(locali[sz]er|locator|scout|survey|surview|topogram|scano(gram|scope)?|loc"
    r"|3[ -]?plane)(?![a-z])",
    re.IGNORECASE,
)
_FLUOROSCOPY = re.compile(r"\b(FLUORO|FLUOROSCOPY)\b")
_DIFFUSION = re.compile(r"\b(DIFFUSION|TRACEW|ADC|EADC|FA|TENSOR)\b")


def words(value: object) -> str:
    """``CT_SOM5 MIP`` becomes ``CT SOM5 MIP``: upper case, one space between words."""
    return " ".join(re.findall(r"[A-Z0-9]+", str(value).upper()))


def _any(pattern: re.Pattern[str], values: Iterable[object]) -> bool:
    return any(pattern.search(words(v)) for v in values)


def _details(image_type: list[str]) -> list[str]:
    """The values after the first two, which only say ORIGINAL or DERIVED, PRIMARY or SECONDARY."""
    return image_type[2:]


def is_computed(image_type: list[str], others: Iterable[object], codes: Iterable[str]) -> bool:
    """``others``: further coded values, such as the volume based calculation technique."""
    return (
        _any(_COMPUTED, [*_details(image_type), *others])
        or not _COMPUTED_CODES.isdisjoint(codes)
        or (_any(_MAP, _details(image_type)) and "ORIGINAL" not in image_type[:1])
    )


def original_and_map(image_type: list[str]) -> bool:
    return "ORIGINAL" in image_type[:1] and _any(_MAP, _details(image_type))


def described_as_computed(text: str, modality: str) -> bool:
    """A hint from free text. In MR, "MPR" is also short for the MPRAGE sequence."""
    text = words(text)
    if modality == "MR":
        text = re.sub(r"\bMPR\b", " ", text)
    return bool(_COMPUTED_TEXT.search(text))


def is_localizer(image_type: list[str], scan_options: Iterable[object]) -> bool:
    return _any(_LOCALIZER, [*_details(image_type), *scan_options])


def described_as_localizer(text: str) -> bool:
    return bool(_LOCALIZER_TEXT.search(text))


def is_fluoroscopy(image_type: list[str], scan_options: Iterable[object]) -> bool:
    return _any(_FLUOROSCOPY, [*_details(image_type), *scan_options])


def is_mosaic(image_type: list[str]) -> bool:
    return "MOSAIC" in image_type


def shows_diffusion(image_type: list[str]) -> bool:
    return _any(_DIFFUSION, _details(image_type))
