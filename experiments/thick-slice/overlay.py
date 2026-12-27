"""A slice of the image with outlines of label maps drawn on it, side by side.

    python overlay.py <image.nii.gz> <out.png> --labels old.nii.gz new.nii.gz [--slice N] [--axis A]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from trasluz.core.volume import Volume, load_nifti


def draw(ax, image, labels, axis: int, k: int, box=None, only=None, near=None) -> None:
    """``near``: how far each pixel is from the outline (refine); the line then runs between pixels."""
    rows, cols = (a for a in range(3) if a != axis)
    pixel = np.take(image.data, k, axis=axis).astype(float)
    lo, hi = np.percentile(pixel, [1, 99.5])
    size = (image.spacing[rows], image.spacing[cols])
    ax.imshow(pixel, cmap="gray", vmin=lo, vmax=hi, interpolation="nearest", aspect=size[0] / size[1])
    if labels is not None:
        part = np.take(labels.data, k, axis=axis)
        values = [int(v) for v in np.unique(part) if v and (only is None or v in only)]
        away = None if near is None else np.maximum(np.take(near.data, k, axis=axis), 1e-3)
        for v in values:
            if away is not None:
                level = np.where(part == v, away, -away)
                ax.contour(level, [0.0], colors=[plt.cm.tab20(v % 20)], linewidths=0.9)
                continue
            mask = np.repeat(np.repeat(part == v, 6, 0), 6, 1).astype(float)
            extent = np.arange(mask.shape[1]) / 6 - 0.5 + 1 / 12, np.arange(mask.shape[0]) / 6 - 0.5 + 1 / 12
            ax.contour(*extent, mask, [0.5], colors=[plt.cm.tab20(v % 20)], linewidths=0.9)
    if box is not None:
        ax.set_xlim(box[2], box[3])
        ax.set_ylim(box[1], box[0])
    ax.set_axis_off()


def around(labels: Volume, axis: int, k: int, margin_mm: float = 12.0, only=None):
    part = np.take(labels.data, k, axis=axis)
    part = part > 0 if only is None else np.isin(part, only)
    rows, cols = (a for a in range(3) if a != axis)
    out = []
    for n, a in enumerate((rows, cols)):
        at = np.flatnonzero(part.any(axis=1 - n))
        m = margin_mm / labels.spacing[a]
        out += [max(at[0] - m, 0), min(at[-1] + m, labels.shape[a])]
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("image", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--labels", type=Path, nargs="+", required=True)
    p.add_argument("--outlines", type=Path, help="of the last label map (refine/outline.nii.gz)")
    p.add_argument("--slice", type=int)
    p.add_argument("--axis", type=int)
    p.add_argument("--only", type=int, nargs="*")
    p.add_argument("--box", type=float, nargs=4, help="rows and columns to show")
    p.add_argument("--turn", type=int, default=0, help="quarter turns are left to the viewer; 1 swaps axes")
    a = p.parse_args()
    image, maps = load_nifti(a.image), [load_nifti(q) for q in a.labels]
    near = [load_nifti(a.outlines)] if a.outlines else []
    axis = int(np.argmax(image.spacing)) if a.axis is None else a.axis
    if a.turn:
        order = [1, 0, 2] if axis == 2 else [0, 2, 1] if axis == 0 else [2, 1, 0]
        turned = [Volume(v.data.transpose(order), v.affine[:, [*order, 3]]) for v in (image, *maps, *near)]
        image, maps, near = turned[0], turned[1 : len(maps) + 1], turned[len(maps) + 1 :]
    counts = (maps[0].data > 0).sum(axis=tuple(x for x in range(3) if x != axis))
    k = int(counts.argmax()) if a.slice is None else a.slice
    box = a.box or around(maps[0], axis, k, only=a.only)
    fig, axes = plt.subplots(1, len(maps) + 1, figsize=(8 * (len(maps) + 1), 10), dpi=110)
    draw(axes[0], image, None, axis, k, box)
    for ax, m in zip(axes[1:], maps, strict=True):
        draw(ax, image, m, axis, k, box, a.only, near[0] if near and m is maps[-1] else None)
    fig.tight_layout(pad=0.2)
    fig.savefig(a.out)


if __name__ == "__main__":
    main()
