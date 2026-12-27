"""Drawing: grey pictures, lines and short labels as numpy arrays, and a PNG writer.

What a picture may hold is decided here and not by who orders it:

- of an original image only what lies near the model is shown (``only_near``). Scanners and film
  printers write names, dates and numbers in the margins and corners; those are far from the model
  and stay black. Nothing is read from a header into a picture;
- words come from a fixed set: the letters of the sides, a scale, a number of a slice, and the ids
  that the tools use. No name of a disease, no text from outside.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from functools import cache

import numpy as np
import vtkmodules.vtkRenderingFreeType  # noqa: F401 - gives the text renderer its fonts
from scipy import ndimage
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.vtkRenderingCore import vtkTextProperty, vtkTextRenderer

#: How much of an original image is shown around the model.
MARGIN_MM = 25.0
WHITE, GREY = (255, 255, 255), (150, 150, 150)
#: Told apart by people who do not see red and green, and by lightness.
FRESH, BEFORE = (255, 176, 0), (90, 190, 255)
FOUND = (0, 220, 170)


@dataclass(frozen=True)
class Picture:
    """``rgb`` is (rows, columns, 3) in 8 bits. ``facts`` says in numbers what is drawn."""

    rgb: np.ndarray
    facts: dict
    #: Whether pixels of an original image are in it. Decides who may see it.
    holds_scan: bool

    def png(self) -> bytes:
        return png(self.rgb)


def png(rgb: np.ndarray) -> bytes:
    rows, columns, _ = rgb.shape
    raw = np.hstack([np.zeros((rows, 1), np.uint8), rgb.astype(np.uint8).reshape(rows, -1)])

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    head = struct.pack(">IIBBBBB", columns, rows, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
        + chunk(b"IDAT", zlib.compress(raw.tobytes(), 6)) + chunk(b"IEND", b"")
    )  # fmt: skip


def grey(image: np.ndarray, low: float, high: float) -> np.ndarray:
    x = np.clip((image.astype(np.float32) - low) / max(high - low, 1e-6), 0, 1)
    return np.repeat((255 * x[..., None]).astype(np.uint8), 3, axis=2)


def window(image: np.ndarray, where: np.ndarray | None = None) -> tuple[float, float]:
    """Grey values for black and white: nearly the whole range of what is looked at."""
    x = image[where] if where is not None and where.any() else image
    low, high = np.percentile(x.astype(np.float32), [1, 99.5])
    return float(low), float(max(high, low + 1e-3))


def only_near(rgb: np.ndarray, near: np.ndarray) -> np.ndarray:
    return np.where(near[..., None], rgb, 0).astype(np.uint8)


@dataclass(frozen=True)
class Canvas:
    """A slice or a radiograph drawn with square pixels. Positions are given in the image's own."""

    rgb: np.ndarray
    origin: np.ndarray
    scale: np.ndarray
    """Pixels of the canvas per pixel of the image, along rows and columns."""

    @classmethod
    def of(cls, rgb: np.ndarray, pitch: np.ndarray, box: tuple[slice, slice], per_mm: float) -> Canvas:
        part = rgb[box]
        scale = np.asarray(pitch, dtype=float) * per_mm
        shape = np.maximum(np.round(np.array(part.shape[:2]) * scale), 1).astype(int)
        grid = np.meshgrid(*((np.arange(n) + 0.5) / s - 0.5 for n, s in zip(shape, scale, strict=True)),
                           indexing="ij")  # fmt: skip
        out = [
            ndimage.map_coordinates(part[..., c].astype(np.float32), grid, order=1, mode="nearest")
            for c in range(3)
        ]
        return cls(np.stack(out, axis=-1).round().astype(np.uint8),
                   np.array([box[0].start, box[1].start], dtype=float), scale)  # fmt: skip

    def spot(self, positions: np.ndarray) -> np.ndarray:
        return (np.asarray(positions, dtype=float) - self.origin + 0.5) * self.scale - 0.5

    def line(self, positions: np.ndarray, colour, width: float = 1.4) -> None:
        draw_line(self.rgb, self.spot(positions), colour, width)


def draw_line(rgb: np.ndarray, spots: np.ndarray, colour, width: float = 1.4) -> None:
    """A line through (row, column) positions, with soft edges. Changes ``rgb``."""
    if len(spots) < 2:
        return
    a, b = spots[:-1], spots[1:]
    count = np.maximum(np.ceil(np.linalg.norm(b - a, axis=1) / 0.35).astype(int), 1)
    of = np.repeat(np.arange(len(a)), count)
    t = (np.arange(len(of)) - np.repeat(np.cumsum(count) - count, count)) / count[of]
    at = a[of] + t[:, None] * (b - a)[of]
    reach = int(np.ceil(width / 2 + 1))
    cover = np.zeros(rgb.shape[:2], dtype=np.float32)
    base = np.rint(at).astype(int)
    for i in range(-reach, reach + 1):
        for j in range(-reach, reach + 1):
            cell = base + [i, j]
            ok = ((cell >= 0) & (cell < rgb.shape[:2])).all(axis=1)
            share = np.clip(width / 2 + 0.5 - np.linalg.norm(cell - at, axis=1), 0, 1)
            np.maximum.at(cover, tuple(cell[ok].T), share[ok].astype(np.float32))
    mixed = rgb + cover[..., None] * (np.asarray(colour, dtype=np.float32) - rgb)
    rgb[:] = mixed.round().astype(np.uint8)


@cache
def _letters(text: str, size: int) -> np.ndarray:
    """How strongly each pixel of a short text is inked, 0 to 1."""
    look = vtkTextProperty()
    look.SetFontFamilyToArial()
    look.SetFontSize(size)
    look.SetColor(1, 1, 1)
    image, held = vtkImageData(), [0, 0]
    if not vtkTextRenderer.GetInstance().RenderString(look, text, image, held, 72):
        raise RuntimeError("the text renderer has no font")
    columns, rows, _ = image.GetDimensions()
    alpha = vtk_to_numpy(image.GetPointData().GetScalars())[:, 3].reshape(rows, columns)
    ink = alpha[::-1].astype(np.float32) / 255
    used = np.argwhere(ink > 0)
    low, high = used.min(axis=0), used.max(axis=0) + 1
    return ink[low[0] : high[0], low[1] : high[1]]


def write(rgb: np.ndarray, text: str, at: tuple[int, int], colour=WHITE, size: int = 15) -> None:
    """A short text with its upper left corner at (row, column); negative counts from the far end."""
    ink = _letters(text, size)
    r = at[0] if at[0] >= 0 else rgb.shape[0] + at[0] - ink.shape[0] + 1
    c = at[1] if at[1] >= 0 else rgb.shape[1] + at[1] - ink.shape[1] + 1
    r, c = max(r, 0), max(c, 0)
    part = rgb[r : r + ink.shape[0], c : c + ink.shape[1]]
    ink = ink[: part.shape[0], : part.shape[1], None]
    dark = part * (1 - 0.6 * ndimage.maximum_filter(ink, size=(5, 5, 1)))
    part[:] = (dark + ink * (np.asarray(colour, dtype=np.float32) - dark)).round().astype(np.uint8)


def mark_sides(rgb: np.ndarray, sides: dict[str, str]) -> None:
    """The letters of the sides at the middle of each edge: L, R, A, P, S, I."""
    rows, columns = rgb.shape[:2]
    write(rgb, sides["left"], (rows // 2 - 8, 5))
    write(rgb, sides["right"], (rows // 2 - 8, -6))
    write(rgb, sides["top"], (5, columns // 2 - 5))
    write(rgb, sides["bottom"], (-6, columns // 2 - 5))


def mark_scale(rgb: np.ndarray, per_mm: float) -> None:
    """A bar of 10 mm in the lower left corner."""
    length, row = round(10 * per_mm), rgb.shape[0] - 9
    rgb[row : row + 3, 9 : 9 + length] = WHITE
    write(rgb, "10 mm", (row - 16, 9), size=12)


def beside(pictures: list[np.ndarray], columns: int, gap: int = 6) -> np.ndarray:
    """Pictures in rows, each cell as large as the largest."""
    high = max(p.shape[0] for p in pictures)
    wide = max(p.shape[1] for p in pictures)
    lines = -(-len(pictures) // columns)
    out = np.full(
        (lines * (high + gap) - gap, min(columns, len(pictures)) * (wide + gap) - gap, 3), 40, np.uint8
    )
    for n, p in enumerate(pictures):
        r, c = n // columns * (high + gap), n % columns * (wide + gap)
        out[r : r + high, c : c + wide] = 0
        out[r : r + p.shape[0], c : c + p.shape[1]] = p
    return out
