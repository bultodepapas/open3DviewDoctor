"""Narrow rods at every tilt: what choosing the reach does to their volume and surface.

Analytic truth, no data needed. Slices 4.4 mm apart, 0.5 mm pixels, 8 slice positions, rods 60 mm
long. Compare with narrow.py, whose rods lie in the slice plane.

    python narrow_reach.py
"""

from __future__ import annotations

import numpy as np
from narrow import INTERVAL, measure

from trasluz.core.volume import Volume
from trasluz.phantoms import Cylinder, make_grid
from trasluz.prepare import interpolate_labels

SHAPE = (150, 60, 17)


def main() -> None:
    print("volume change % / mean surface error mm; how often each reach was chosen of 8 positions")
    print(
        f"{'width tilt':12s}{'repeated':>16s}{'reach 0.5':>16s}{'chosen':>16s}   0.5/0.75/1  too few"
    )
    for width in (3, 4, 6, 8, 10, 16):
        for tilt in (0, 30, 45, 60, 75, 90):
            a = np.radians(tilt)
            rod = Cylinder((0, 0, 0), (np.sin(a), 0, np.cos(a)), width / 2, 60)
            rows, reaches, few = [], [], 0
            for shift in np.arange(8) / 8 * INTERVAL:
                grid = make_grid(SHAPE, (0.5, 0.5, INTERVAL), centre=(0, 0, shift))
                empty = Volume(np.zeros(SHAPE, dtype=np.uint8), grid)
                points = empty.index_to_patient(np.moveaxis(np.indices(SHAPE), 0, -1))
                thick = empty.with_data((rod.signed_distance(points) < 0).astype(np.uint8))
                if not thick.data.any():
                    continue
                usual = interpolate_labels(thick, target_spacing_mm=1.0, choose_reach=False)
                new = interpolate_labels(thick, target_spacing_mm=1.0, choose_reach=True)
                fill = new.record.structures[0]
                reaches.append(fill.reach_intervals)
                few += fill.hold_out.result == "too_few_slices"
                rows.append([measure(v, rod) for v in (thick, usual.volume, new.volume)])
            cells = "".join(f"{v:+8.1f} /{e:6.3f}" for v, e in np.mean(rows, axis=0))
            counts = "/".join(str(reaches.count(r)) for r in (0.5, 0.75, 1.0))
            print(f"{width:3d} mm {tilt:3d}° {cells}   {counts:10s} {few}")


if __name__ == "__main__":
    main()
