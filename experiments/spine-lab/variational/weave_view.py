"""Offline, display-only comparison of native planes and two interpolants."""

import base64
import json
from pathlib import Path

import numpy as np


def _encode(array):
    """Store X fastest for canvas scanlines. Pack the mask low bit first."""
    if array.dtype == bool:
        data = np.packbits(array.T, bitorder="little")
    else:
        if array.dtype.kind not in "iuf" or not np.isfinite(array).all():
            raise ValueError("Expected a finite real grayscale volume")
        clipped = np.clip(array, 0, 1).astype(np.float32, copy=False)
        data = np.rint(clipped * 255).astype(np.uint8).T
    return base64.b64encode(data.tobytes()).decode("ascii")


def render(native, linear, fused, support, spacing, factor) -> str:
    """Embed X,Y,Z arrays. Spacing refers to the finer, reconstructed grid."""
    if not isinstance(factor, (int, np.integer)) or isinstance(factor, bool) or factor < 1:
        raise ValueError("Expected a positive integer factor")
    factor = int(factor)
    spacing = np.asarray(spacing, dtype=float)
    if spacing.shape != (3,) or not np.isfinite(spacing).all() or np.any(spacing <= 0):
        raise ValueError("Expected three positive finite pitches")
    if native.ndim != 3 or not native.size:
        raise ValueError("Expected a nonempty X,Y,Z volume")
    w, h, d = native.shape
    shape = (w, h, (d - 1) * factor + 1)
    if any(a.shape != shape for a in (linear, fused, support)) or support.dtype != bool:
        raise ValueError("Expected matching fine grids and a boolean support mask")
    if any(a.dtype == bool for a in (native, linear, fused)):
        raise ValueError("Expected grayscale intensities")
    meta = {"shape": shape, "spacing": spacing.tolist(), "factor": factor}
    page = Path(__file__).with_name("weave_view.html.in").read_text(encoding="utf-8")
    page = page.replace("@@GRID@@", json.dumps(meta, allow_nan=False))
    for key, array in (("MASK", support), ("RAW", native), ("LINEAR", linear), ("FUSED", fused)):
        page = page.replace(f"@@{key}@@", _encode(array))
    return page
