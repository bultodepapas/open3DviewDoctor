"""Run the unchanged Variational 16 volume solver on any withheld planes.

This gives a like-for-like comparison on planes that neither lab used while
its settings were chosen. It reads the same stacks and the same window.
"""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "variational"))


def predict(stacks, window, planes, keys=("source", "ax3", "ax4", "ax5")):
    """Withheld reference planes as Fusion 16 predicts them, with their targets."""
    import fusion_volume
    from elastic import Slab

    from trasluz.core.volume import Volume

    low, high = window
    source = stacks[keys[0]]
    affine = source.affine.copy()
    affine[:3, 3] = source.affine[:3, :3] @ np.array([low[0], low[1], 0.0]) + source.affine[:3, 3]
    data = source.data[low[0] : high[0], low[1] : high[1], :]
    hide = np.asarray(planes)
    keep = np.ones(data.shape[2], bool)
    keep[hide] = False
    lo, hi = np.percentile(data[:, :, keep], [0.25, 99.8])
    x = np.full(data.shape, np.nan, dtype="f")
    x[:, :, keep] = (data[:, :, keep] - lo) / (hi - lo)
    slab = Slab(Volume(x, affine), source.thickness, 1.0, 0.0)
    views = [
        Slab.prepare(Volume(stacks[k].data, stacks[k].affine), stacks[k].thickness)
        for k in keys[1:]
    ]
    estimate = fusion_volume.reconstruct(slab, views, hidden=hide, factor=3).prediction[:, :, hide]
    target = (data[:, :, hide].astype(float) - lo) / (hi - lo)
    return estimate, target
