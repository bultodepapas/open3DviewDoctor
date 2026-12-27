"""Label maps as a segmentation model leaves them: made on a coarse grid, copied to a finer one."""

import numpy as np

from trasluz.core.volume import Volume
from trasluz.phantoms import Phantom

MODEL_MM = 1.5
SCAN_MM = (0.8, 0.8, 1.0)


def terraced(make, shift=(0.0, 0.0, 0.0), scan=SCAN_MM, model_mm=MODEL_MM, **options) -> tuple:
    """The phantom on the scan's grid, and its labels taken from a ``model_mm`` grid by
    nearest neighbour. ``shift`` (mm) places the coarse grid."""
    coarse = make(spacing=(model_mm,) * 3, grid_shift=shift, subsamples=1, **options)
    fine: Phantom = make(spacing=scan, subsamples=1, **options)
    index = np.stack(np.meshgrid(*map(np.arange, fine.labels.shape), indexing="ij"), -1)
    near = coarse.labels.patient_to_index(fine.labels.index_to_patient(index))
    near = np.rint(near).astype(int)
    inside = np.all((near >= 0) & (near < coarse.labels.shape), axis=-1)
    data = np.zeros(fine.labels.shape, dtype=np.uint16)
    data[inside] = coarse.labels.data[tuple(near[inside].T)]
    return fine, Volume(data=data, affine=fine.labels.affine)
