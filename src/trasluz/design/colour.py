"""Colour arithmetic: sRGB, OKLab, CIEDE2000, WCAG contrast and colour-vision simulation.

Used to build and to test the palette. Colours are sRGB triples 0-255 at the edges
and floating-point arrays inside.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

RGB = tuple[int, int, int]

VISIONS = ("normal", "protanopia", "deuteranopia", "tritanopia")

# Machado, Oliveira and Fernandes 2009, "A Physiologically-based Model for Simulation
# of Color Vision Deficiency", severity 1.0. Applied to linear RGB.
_SIMULATION = {
    "protanopia": (
        (0.152286, 1.052583, -0.204868),
        (0.114503, 0.786281, 0.099216),
        (-0.003882, -0.048116, 1.051998),
    ),
    "deuteranopia": (
        (0.367322, 0.860646, -0.227968),
        (0.280085, 0.672501, 0.047413),
        (-0.011820, 0.042940, 0.968881),
    ),
    "tritanopia": (
        (1.255528, -0.076749, -0.178779),
        (-0.078411, 0.930809, 0.147602),
        (0.004733, 0.691367, 0.303900),
    ),
}

# Ottosson 2020, OKLab: linear sRGB to cone response, and cube-rooted response to Lab.
_M1 = np.array(
    [
        [0.4122214708, 0.5363325363, 0.0514459929],
        [0.2119034982, 0.6806995451, 0.1073969566],
        [0.0883024619, 0.2817188376, 0.6299787005],
    ]
)
_M2 = np.array(
    [
        [0.2104542553, 0.7936177850, -0.0040720468],
        [1.9779984951, -2.4285922050, 0.4505937099],
        [0.0259040371, 0.7827717662, -0.8086757660],
    ]
)
# IEC 61966-2-1 primaries, D65.
_XYZ = np.array(
    [
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ]
)


def from_hex(text: str) -> RGB:
    if len(text) != 7 or text[0] != "#":
        raise ValueError(f"not a #rrggbb colour: {text!r}")
    return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)


def to_hex(rgb: Sequence[int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def to_linear(rgb: Sequence[float]) -> np.ndarray:
    c = np.asarray(rgb, dtype=float) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def from_linear(linear: np.ndarray) -> RGB:
    c = np.clip(linear, 0.0, 1.0)
    s = np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
    r, g, b = (round(float(v) * 255) for v in s)
    return r, g, b


def oklab(rgb: Sequence[float]) -> np.ndarray:
    return _M2 @ np.cbrt(_M1 @ to_linear(rgb))


def oklch(rgb: Sequence[float]) -> tuple[float, float, float]:
    """Lightness 0-1, chroma, hue in degrees."""
    lightness, a, b = oklab(rgb)
    return float(lightness), math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360.0


def from_oklch(lightness: float, chroma: float, hue: float) -> RGB:
    """Nearest sRGB colour. Raises if the colour is clearly outside sRGB."""
    h = math.radians(hue)
    lab = np.array([lightness, chroma * math.cos(h), chroma * math.sin(h)])
    linear = np.linalg.solve(_M1, np.linalg.solve(_M2, lab) ** 3)
    if linear.min() < -0.005 or linear.max() > 1.005:
        raise ValueError(f"oklch({lightness}, {chroma}, {hue}) is outside sRGB")
    return from_linear(linear)


def oklab_distance(a: Sequence[int], b: Sequence[int]) -> float:
    return float(np.linalg.norm(oklab(a) - oklab(b)))


def simulate(rgb: Sequence[int], vision: str) -> RGB:
    """How ``rgb`` looks with one type of dichromacy. ``normal`` returns it unchanged."""
    if vision == "normal":
        r, g, b = rgb
        return r, g, b
    return from_linear(np.array(_SIMULATION[vision]) @ to_linear(rgb))


def cielab(rgb: Sequence[float]) -> tuple[float, float, float]:
    """CIE L*a*b*, D65."""
    xyz = _XYZ @ to_linear(rgb) / _XYZ.sum(axis=1)
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return float(116 * f[1] - 16), float(500 * (f[0] - f[1])), float(200 * (f[1] - f[2]))


def lab_ciede2000(lab1: Sequence[float], lab2: Sequence[float]) -> float:
    """CIEDE2000, after Sharma, Wu and Dalal 2005. All weights 1."""
    (l1, a1, b1), (l2, a2, b2) = lab1, lab2
    mean_c7 = ((math.hypot(a1, b1) + math.hypot(a2, b2)) / 2) ** 7
    g = 0.5 * (1 - math.sqrt(mean_c7 / (mean_c7 + 25.0**7)))
    a1, a2 = a1 * (1 + g), a2 * (1 + g)
    c1, c2 = math.hypot(a1, b1), math.hypot(a2, b2)
    h1 = math.degrees(math.atan2(b1, a1)) % 360 if c1 else 0.0
    h2 = math.degrees(math.atan2(b2, a2)) % 360 if c2 else 0.0
    dh = 0.0
    mean_h = h1 + h2
    if c1 * c2:
        dh = (h2 - h1 + 180) % 360 - 180
        if h2 - h1 == 180:
            dh = 180.0
        mean_h = (h1 + h2) / 2
        if abs(h1 - h2) > 180:
            mean_h += 180 if h1 + h2 < 360 else -180
    d_l, d_c = l2 - l1, c2 - c1
    d_h = 2 * math.sqrt(c1 * c2) * math.sin(math.radians(dh) / 2)
    mean_l, mean_c = (l1 + l2) / 2, (c1 + c2) / 2
    t = (
        1
        - 0.17 * math.cos(math.radians(mean_h - 30))
        + 0.24 * math.cos(math.radians(2 * mean_h))
        + 0.32 * math.cos(math.radians(3 * mean_h + 6))
        - 0.20 * math.cos(math.radians(4 * mean_h - 63))
    )
    s_l = 1 + 0.015 * (mean_l - 50) ** 2 / math.sqrt(20 + (mean_l - 50) ** 2)
    s_c, s_h = 1 + 0.045 * mean_c, 1 + 0.015 * mean_c * t
    r_c = 2 * math.sqrt(mean_c**7 / (mean_c**7 + 25.0**7))
    r_t = -r_c * math.sin(math.radians(60 * math.exp(-(((mean_h - 275) / 25) ** 2))))
    x_l, x_c, x_h = d_l / s_l, d_c / s_c, d_h / s_h
    return math.sqrt(x_l**2 + x_c**2 + x_h**2 + r_t * x_c * x_h)


def ciede2000(a: Sequence[int], b: Sequence[int]) -> float:
    """0 is identical; about 1 is just noticeable side by side."""
    return lab_ciede2000(cielab(a), cielab(b))


def worst_separation(a: Sequence[int], b: Sequence[int]) -> tuple[float, str]:
    """The smallest CIEDE2000 distance over normal vision and the three simulations."""
    return min((ciede2000(simulate(a, v), simulate(b, v)), v) for v in VISIONS)


def relative_luminance(rgb: Sequence[int]) -> float:
    return float(np.dot([0.2126, 0.7152, 0.0722], to_linear(rgb)))


def contrast_ratio(a: Sequence[int], b: Sequence[int]) -> float:
    """WCAG 2.x contrast ratio, 1 to 21."""
    x, y = relative_luminance(a), relative_luminance(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)
