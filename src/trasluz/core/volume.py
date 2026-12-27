"""A voxel grid with its position in the patient, in LPS millimetres."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import nibabel as nib
import numpy as np

from .coords import LPS_RAS


@dataclass(frozen=True)
class Volume:
    """A 3D array and the affine that places it in the patient.

    ``data[i, j, k]`` is the voxel with index (i, j, k). ``affine`` is a 4x4
    matrix taking the homogeneous index (i, j, k, 1) to the LPS position, in
    millimetres, of the centre of that voxel. The index axes carry no anatomical
    meaning by themselves; only the affine does.
    """

    data: np.ndarray
    affine: np.ndarray

    def __post_init__(self) -> None:
        affine = np.array(self.affine, dtype=np.float64)
        if self.data.ndim != 3:
            raise ValueError(f"a Volume is 3D; got an array with shape {self.data.shape}")
        if affine.shape != (4, 4):
            raise ValueError(f"the affine must be 4x4; got {affine.shape}")
        if not np.allclose(affine[3], [0.0, 0.0, 0.0, 1.0]):
            raise ValueError("the last row of the affine must be 0 0 0 1")
        if not np.all(np.isfinite(affine)):
            raise ValueError("the affine contains a value that is not finite")
        if abs(np.linalg.det(affine[:3, :3])) < 1e-12:
            raise ValueError("the affine is singular: two grid axes are parallel or one is zero")
        affine.setflags(write=False)
        object.__setattr__(self, "affine", affine)

    # -- geometry ---------------------------------------------------------

    @property
    def shape(self) -> tuple[int, int, int]:
        return tuple(int(n) for n in self.data.shape)  # type: ignore[return-value]

    @property
    def spacing(self) -> tuple[float, float, float]:
        """Distance in millimetres between neighbouring voxels along i, j and k."""
        return tuple(float(np.linalg.norm(self.affine[:3, c])) for c in range(3))  # type: ignore[return-value]

    @property
    def direction(self) -> np.ndarray:
        """3x3 matrix whose columns are the unit LPS directions of the i, j and k axes."""
        return self.affine[:3, :3] / np.array(self.spacing)

    @property
    def origin(self) -> np.ndarray:
        """LPS position of the centre of voxel (0, 0, 0)."""
        return self.affine[:3, 3].copy()

    @property
    def determinant(self) -> float:
        """Signed determinant of the linear part. Its magnitude is the voxel volume in mm^3.

        The sign says whether the index axes (i, j, k) form a right-handed set in the
        patient. Either sign is a valid way to store a scan; what must never happen is
        the sign changing between two artefacts that claim to share a grid.
        """
        return float(np.linalg.det(self.affine[:3, :3]))

    @property
    def voxel_volume_mm3(self) -> float:
        return abs(self.determinant)

    def index_to_patient(self, ijk: np.ndarray) -> np.ndarray:
        """LPS millimetres of voxel-centre indices of shape (..., 3). Indices may be fractional."""
        ijk = np.asarray(ijk, dtype=np.float64)
        return ijk @ self.affine[:3, :3].T + self.affine[:3, 3]

    def patient_to_index(self, xyz: np.ndarray) -> np.ndarray:
        """Fractional voxel indices of LPS points of shape (..., 3)."""
        xyz = np.asarray(xyz, dtype=np.float64)
        inv = np.linalg.inv(self.affine)
        return xyz @ inv[:3, :3].T + inv[:3, 3]

    def same_grid(self, other: Volume, tol_mm: float = 1e-3) -> bool:
        """True if both volumes have the same shape and their voxel centres coincide."""
        if self.shape != other.shape:
            return False
        corners = np.array(
            [[i, j, k] for i in (0, self.shape[0] - 1) for j in (0, self.shape[1] - 1) for k in (0, self.shape[2] - 1)],
            dtype=np.float64,
        )
        d = self.index_to_patient(corners) - other.index_to_patient(corners)
        return bool(np.max(np.linalg.norm(d, axis=1)) <= tol_mm)

    def with_data(self, data: np.ndarray) -> Volume:
        """A volume on the same grid with other voxel values (for example a label map)."""
        if tuple(data.shape) != self.shape:
            raise ValueError(f"shape {data.shape} does not match the grid {self.shape}")
        return replace(self, data=data)


def holds_one_volume(shape: tuple[int, ...]) -> bool:
    """True for a 3D file, or one whose axes after the third all have length 1.

    A length of 1 on one of the first three axes is never dropped: the affine belongs to
    those axes, and dropping one would turn time into depth.
    """
    return len(shape) >= 3 and all(n == 1 for n in shape[3:])


def load_nifti(path: str | Path) -> Volume:
    """Read a NIfTI file. The file's RAS affine is converted to LPS.

    Integer files keep their integer type, so label maps stay exact.
    """
    img = nib.load(str(path))
    data = np.asanyarray(img.dataobj)
    if not holds_one_volume(data.shape):
        raise ValueError(f"{path}: expected a 3D image, got shape {img.shape}")
    data = data.reshape(data.shape[:3], order="A")
    return Volume(data=np.ascontiguousarray(data), affine=LPS_RAS @ np.asarray(img.affine, dtype=np.float64))


def save_nifti(volume: Volume, path: str | Path) -> None:
    """Write a NIfTI file. The LPS affine is converted to the RAS affine NIfTI expects."""
    affine_ras = LPS_RAS @ volume.affine
    img = nib.Nifti1Image(volume.data, affine_ras)
    img.set_sform(affine_ras, code=1)
    img.set_qform(affine_ras, code=1)
    img.header.set_xyzt_units("mm")
    nib.save(img, str(path))
