"""Optional local dark responses on the acquired plane, never joined in 3D."""

import numpy as np
from observations import trace
from PIL import Image, ImageDraw
from scipy import ndimage as nd


def responses(data, inside):
    """Trace only compact, closed responses stable at two smoothing scales."""
    centre = nd.gaussian_filter(data, 0.7)
    background = nd.gaussian_filter(data, 3.8)
    a = background - centre
    b = background - nd.gaussian_filter(data, 1.1)
    candidates = (
        inside & (a > 0.155) & (b > 0.115) & (background > 0.52) & (nd.maximum_filter(a, 5) == a)
    )
    hits = []
    for row, col in np.argwhere(candidates):
        r = (slice(row - 10, row + 11), slice(col - 10, col + 11))
        if a[r].shape != (21, 21):
            continue
        # Search for peaks inside the proxy. Permit the contrast response to
        # cross its approximate edge. The proxy is not a segmentation mask.
        ok = nd.binary_dilation(inside[r], iterations=4)
        p = trace(-a[r], ok, (10, 10), -0.58 * a[row, col])
        q = trace(-b[r], ok, (10, 10), -0.58 * b[row, col])
        if p is None or q is None or np.ptp(p, axis=0).max() > 8.5:
            continue
        if (
            np.linalg.norm(p.mean(0) - q.mean(0)) > 1
            or np.linalg.norm(np.ptp(p, axis=0) - np.ptp(q, axis=0)) > 2
        ):
            continue
        hits.append((p[:, ::-1] + [col - 10, row - 10]).round(4))
    return hits


def locations(card, index, groups, marks, file):
    if card["series"] not in ("ax3", "ax4", "ax5") or "Space" not in groups:
        return {}
    inv = np.linalg.inv(card["matrix"])
    old = [
        (np.array(mark["xyz"]) @ inv[:2, :3].T + inv[:2, 3]).round(4)
        for mark in marks
        if mark["card"] == index
    ]
    with Image.open(file) as image:
        if list(image.size) != card["size"]:
            raise ValueError("Wrong card dimensions")
        data = np.asarray(image.convert("L"), float) / 255.0
        mask = Image.new("1", image.size)
    draw = ImageDraw.Draw(mask)
    for path in groups["Space"]["spinal_canal"]:
        draw.polygon([tuple(p) for p in path], fill=1)
    other = []
    for p in responses(data, np.asarray(mask, bool)):
        if all(np.linalg.norm(p.mean(0) - q.mean(0)) > 3.7 for q in old + other):
            other.append(p)
    return {
        k: [p.tolist() for p in rows] for k, rows in [("repeat", old), ("local", other)] if rows
    }
