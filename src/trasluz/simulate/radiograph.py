"""A real radiograph, as numbers that grow with density, and the machine it was made with.

Only technical header fields are read. Nothing of the header is kept beyond them.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pydicom

from .project import View, standard_view

#: Used when the file does not say how far the source was from the detector. A common distance for
#: a spine on a table; an error here is taken up by the distance of the body from the detector.
USUAL_DISTANCE_MM = 1150.0


@dataclass(frozen=True)
class Radiograph:
    image: np.ndarray
    """Bright is dense, whatever the file said."""
    pixel_mm: float
    """At the detector."""
    source_to_detector_mm: float
    distance_stated: bool
    towards: tuple[str, str] | None
    """What the header says lies towards the right and the bottom edge, e.g. ('L', 'F')."""

    def coarser(self, factor: int) -> Radiograph:
        n = factor
        rows, columns = (s // n for s in self.image.shape)
        block = self.image[: rows * n, : columns * n].reshape(rows, n, columns, n)
        return Radiograph(
            block.mean(axis=(1, 3)), self.pixel_mm * n, self.source_to_detector_mm,
            self.distance_stated, self.towards,
        )  # fmt: skip


class NotUsable(ValueError):
    """The radiograph cannot be compared. The text is one of a few fixed ones."""


def read(path: str | Path) -> Radiograph:
    d = pydicom.dcmread(str(path))
    if d.get("Modality") not in ("CR", "DX", "RG"):
        raise NotUsable("not a radiograph")
    image = d.pixel_array
    if image.ndim != 2:
        raise NotUsable("more than one picture in the file")
    spacing = d.get("ImagerPixelSpacing") or d.get("PixelSpacing")
    if spacing is None or abs(float(spacing[0]) - float(spacing[1])) > 1e-3 * float(spacing[0]):
        raise NotUsable("the size of a pixel is not known")
    image = image.astype(np.float32)
    if str(d.get("PhotometricInterpretation")) == "MONOCHROME1":
        image = image.max() - image
    stated = d.get("DistanceSourceToDetector")
    towards = d.get("PatientOrientation")
    known = towards is not None and len(towards) == 2 and all(str(t) for t in towards)
    return Radiograph(
        image,
        float(spacing[0]),
        float(stated) if stated else USUAL_DISTANCE_MM,
        bool(stated),
        tuple(str(t)[0] for t in towards) if known else None,
    )


def upright(x: Radiograph, sideways: bool | None = None) -> tuple[Radiograph, str]:
    """The picture turned so that head is up and the columns run as in ``project.STANDARD``.

    Returns the name of the standard view it is closest to: ``front`` for a picture whose columns
    run between the patient's sides, ``right_side`` for one whose columns run from front to back.
    The source's side is not in the header field; it makes a small difference that the search for the
    pose takes up only in part, so a caller may try the opposite view as well.
    """
    if x.towards is None:
        if sideways is None:
            raise NotUsable("the file does not say how the patient stood")
        return x, "right_side" if sideways else "front"
    right, down = x.towards
    image = x.image
    if right in "HFSI" and down in "LRAP":
        image, right, down = image.T, down, right
    if right not in "LRAP" or down not in "HFSI":
        raise NotUsable("the file does not say how the patient stood")
    if down in "HS":
        image = image[::-1]
    if right in "RA":
        image = image[:, ::-1]
    name = "front" if right in "LR" else "right_side"
    made = Radiograph(
        np.ascontiguousarray(image), x.pixel_mm, x.source_to_detector_mm, x.distance_stated,
        ("L" if name == "front" else "P", "F"),
    )  # fmt: skip
    return made, name


def view_for(x: Radiograph, name: str, centre: np.ndarray, centre_to_detector_mm: float = 200.0) -> View:
    """The machine of an upright radiograph, with the body's centre in the middle of the beam."""
    size = tuple(n * x.pixel_mm for n in x.image.shape)
    return standard_view(
        name, centre, size, x.pixel_mm, source_to_detector_mm=x.source_to_detector_mm,
        centre_to_detector_mm=centre_to_detector_mm,
    )  # fmt: skip
