"""Narrow rods lying in the slice plane: the volume that interpolation takes away.

Analytic truth, no data needed. Simulated slices 4.4 mm apart, 0.5 mm pixels, 16 slice positions.

    python narrow.py
"""

from __future__ import annotations

import candidates
import numpy as np
from common import refined

from trasluz.core.volume import Volume
from trasluz.phantoms import Cylinder, make_grid
from trasluz.verify.roundtrip import mask_surface, surface_samples

INTERVAL, N = 4.4, 5
RULES = {f"clamp {c}": candidates.Rule(c, cubic=True) for c in (0.25, 0.35, 0.5, 0.75, 1.0)}


def measure(volume: Volume, rod: Cylinder) -> tuple[float, float]:
    points, area = surface_samples(mask_surface(volume), 1.5)
    size = volume.data.sum() * volume.voxel_volume_mm3
    error = np.abs(rod.signed_distance(points)) @ area / area.sum()
    return 100 * (size / rod.volume_mm3 - 1), error


def main() -> None:
    print(
        "mean volume change % / mean surface error mm (slice positions that miss the rod left out)"
    )
    print("width".ljust(8) + "nearest".rjust(16) + "".join(n.rjust(16) for n in RULES))
    for width in (4, 6, 8, 10, 12, 16, 24):
        rod = Cylinder((0, 0, 0), (1, 0, 0), width / 2, 40)
        rows = []
        for shift in np.arange(16) / 16 * INTERVAL:
            shape = (100, 70, 11)
            grid = make_grid(shape, (0.5, 0.5, INTERVAL), centre=(0, 0, shift))
            empty = Volume(np.zeros(shape, dtype=np.uint8), grid)
            points = empty.index_to_patient(np.moveaxis(np.indices(shape), 0, -1))
            thick = empty.with_data((rod.signed_distance(points) < 0).astype(np.uint8))
            if not thick.data.any():
                continue
            out = [measure(thick, rod)]
            for rule in RULES.values():
                data = candidates.shape_based(thick.data, N, (0.5, 0.5), INTERVAL, rule)
                out.append(measure(refined(thick, data, N), rod))
            rows.append(out)
        mean = np.mean(rows, axis=0)
        cells = "".join(f"{v:+8.1f} /{e:6.3f}" for v, e in mean)
        print(f"{width:3d} mm  {cells}   seen in {len(rows)} of 16")


if __name__ == "__main__":
    main()
