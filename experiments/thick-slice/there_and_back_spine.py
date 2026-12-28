"""The same question for the spine model (TotalSpineSeg): are its images where its grid says they are?

    <python with TotalSpineSeg> there_and_back_spine.py      (no model, no GPU)

Its labels are used on its own 1 mm grid (``--iso``) and read from there by place, so only the way
to that grid matters. The value of the test images is the place itself, in mm.
"""

import nibabel as nib
import numpy as np
from totalspineseg.utils.resample import resample

for spacing, count in ((4.5, 23), (5.0, 17), (3.3, 15), (0.6, 400)):
    affine = np.diag([spacing, 1.2, 1.0, 1.0])
    affine[:3, 3] = [-40.0, 12.0, 7.0]
    place = affine[0, 0] * np.arange(count) + affine[0, 3]
    image = nib.Nifti1Image(np.broadcast_to(place[:, None, None], (count, 20, 20)).copy(), affine)
    fine = resample(image, (1.0, 1.0, 1.0))
    seen = fine.get_fdata()[:, 10, 10]
    says = fine.affine[0, 0] * np.arange(len(seen)) + fine.affine[0, 3]
    inside = (says >= place[0]) & (says <= place[-1])
    print(f"samples {spacing} mm apart, {count}: largest error {np.abs(seen - says)[inside].max():.3f} mm")
