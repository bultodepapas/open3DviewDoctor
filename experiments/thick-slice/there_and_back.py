"""Which place of the images a slice gets its label from, in TotalSegmentator's own resampling.

    <python with TotalSegmentator> there_and_back.py      (no model, no GPU)

The images go to the model's 1.5 mm grid with the first and last sample kept in place, the labels
come back with the edges of the first and last voxel kept in place (``change_spacing``, with
``crop_resample`` for the way back). On thick slices the two do not agree. An image whose value is
its own slice number shows it: the value at the place where the label of slice k is read should be k.
"""

from importlib.metadata import version

import nibabel as nib
import numpy as np
from totalsegmentator.resampling import change_spacing

print("TotalSegmentator", version("TotalSegmentator"))
for spacing, count in ((4.5, 23), (5.0, 17), (3.3, 15), (1.5, 120), (0.6, 400)):
    ramp = np.broadcast_to(np.arange(count) * 100.0, (20, 20, count)).copy()
    image = nib.Nifti1Image(ramp, np.diag([1.5, 1.5, spacing, 1.0]))
    seen = change_spacing(image, 1.5, order=3, dtype=np.float32, nr_cpus=1).get_fdata()[10, 10] / 100
    slices = np.array([0, 1, count // 4, count // 2, 3 * count // 4, count - 2, count - 1])
    read = (slices + 0.5) * len(seen) / count - 0.5  # as ``resample_one_hot_crop`` has it
    off = (np.interp(read, np.arange(len(seen)), seen) - slices) * spacing
    print(f"slices {spacing} mm apart, {count}:", "  ".join(f"slice {k}: {mm:+.2f} mm" for k, mm in zip(slices, off)))
