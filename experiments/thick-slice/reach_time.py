"""What choosing the reach adds to the run time. Nothing else should run on the machine.

    python reach_time.py <label map with thin slices> [...]

Pixels are halved where they are larger than 1 mm, and slices left out until they are about 4.5 mm
apart, so that a label map from a 1.5 mm grid gets the size of a routine scan.
"""

from __future__ import annotations

import sys
import time

import numpy as np

from trasluz.core.volume import Volume, load_nifti
from trasluz.prepare import interpolate_labels


def routine(labels: Volume) -> Volume:
    along = int(np.abs(labels.direction[2]).argmax())
    order = [a for a in range(3) if a != along] + [along]
    data, affine = labels.data.transpose(order), labels.affine[:, [*order, 3]].copy()
    if labels.spacing[order[0]] > 1:
        data = data.repeat(2, axis=0).repeat(2, axis=1)
        affine[:3, 3] -= affine[:3, :2].sum(axis=1) / 4
        affine[:3, :2] /= 2
    step = max(round(4.5 / labels.spacing[along]), 1)
    affine[:3, 2] *= step
    return Volume(np.ascontiguousarray(data[:, :, ::step]), affine)


def main() -> None:
    for path in sys.argv[1:]:
        thick = routine(load_nifti(path))
        seconds = {}
        for choose in (False, True):
            runs = []
            for _ in range(3):
                start = time.perf_counter()
                done = interpolate_labels(thick, target_spacing_mm=1.0, choose_reach=choose)
                runs.append(time.perf_counter() - start)
            seconds[choose] = np.median(runs)
        rows = done.record.structures
        longer = sum(r.reach_intervals != 0.5 for r in rows)
        few = sum(r.hold_out.result == "too_few_slices" for r in rows)
        print(
            f"{path.rsplit('/', 1)[-1]}: {thick.shape}, {np.round(thick.spacing, 2).tolist()} mm, "
            f"{len(rows)} structures, {longer} with a longer reach, {few} with too few slices: "
            f"{seconds[False]:.1f} s without the choice, {seconds[True]:.1f} s with it"
        )


if __name__ == "__main__":
    main()
